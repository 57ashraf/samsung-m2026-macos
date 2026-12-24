/*
 *  cache.cpp: page cache for SpliX's rastertoqpdl. Replaces SpliX's own src/cache.cpp.
 *
 *  This program is free software; you can redistribute it and/or modify
 *  it under the terms of the GNU General Public License as published by
 *  the Free Software Foundation; version 2 of the License.
 *
 *  SpliX compresses pages in several threads, faster than a printer prints them. This file
 *  holds the finished pages until the main thread asks for them, in printing order, and
 *  keeps all but CACHESIZE of them on disk.
 *
 *  Why it was replaced: the original used a controller thread woken by counting semaphores.
 *  A wake-up meant for storing a page could be spent on something else, and then a long job
 *  waited forever. Here one lock protects everything and no wake-up can be lost: a waiting
 *  thread always checks the page table itself.
 */
#ifndef DISABLE_THREADS
#include "cache.h"

#include <condition_variable>
#include <errno.h>
#include <map>
#include <mutex>
#include <stdlib.h>
#include <string>
#include <unistd.h>

#include "errlog.h"
#include "page.h"

namespace {

struct Entry {
    Page* page;     // NULL while the page is on disk
    off_t offset;   // where it is in the swap file
};

std::mutex _lock;
std::condition_variable _changed;       // a page arrived, or a compression thread ended

std::map<unsigned long, Entry> _pages;  // finished pages not yet printed, by page number
unsigned long _inMemory = 0;            // how many of them are in memory
unsigned long _threadsLeft = THREADS;   // compression threads that can still add pages
unsigned long _numberOfPages = 0;       // 0 until known
bool _pageLost = false;

CachePolicy _policy = EveryPagesIncreasing;
unsigned long _lastPage = 0;            // last page handed out under this policy

// All swapped pages share one file, deleted as soon as it is open: it disappears with the
// process, even if the job is cancelled.
int _swapFile = -1;
bool _swapUsable = true;
off_t _swapEnd = 0;
const unsigned long SWAP_MARK = 0x53504C4958454E44UL;

bool openSwapFile()
{
    // The macOS print service refuses writes to /tmp, but gives each filter a TMPDIR
    const char* dir = getenv("TMPDIR");
    std::string path = std::string(dir && *dir ? dir : "/tmp") + "/m2026-XXXXXX";

    _swapFile = mkstemp(&path[0]);
    if (_swapFile == -1)
        return false;
    unlink(path.c_str());
    return true;
}

bool swapOut(Entry& entry)
{
    if (_swapFile == -1 && !openSwapFile())
        return false;
    if (lseek(_swapFile, _swapEnd, SEEK_SET) == -1 || !entry.page->swapToDisk(_swapFile))
        return false;
    // SpliX does not check its writes. If the disk is full, this last one fails too.
    if (write(_swapFile, &SWAP_MARK, sizeof(SWAP_MARK)) != (ssize_t)sizeof(SWAP_MARK))
        return false;

    entry.offset = _swapEnd;
    _swapEnd = lseek(_swapFile, 0, SEEK_CUR);
    DEBUGMSG(_("Page %lu swapped to disk"), entry.page->pageNr());
    delete entry.page;
    entry.page = NULL;
    _inMemory--;
    return true;
}

bool swapIn(Entry& entry)
{
    unsigned long mark = 0;

    if (lseek(_swapFile, entry.offset, SEEK_SET) == -1)
        return false;
    entry.page = Page::restoreIntoMemory(_swapFile);
    if (!entry.page)
        return false;
    _inMemory++;
    return read(_swapFile, &mark, sizeof(mark)) == (ssize_t)sizeof(mark) && mark == SWAP_MARK;
}

// Is page a printed after page b?
bool printedAfter(unsigned long a, unsigned long b)
{
    if (_policy != EvenDecreasing)
        return a > b;
    // Even pages from the last to the first, then odd pages from the first to the last
    if (a % 2 != b % 2)
        return a % 2;
    return a % 2 ? a > b : a < b;
}

} // namespace


bool initializeCache()
{
    return true;
}

bool uninitializeCache()
{
    std::lock_guard<std::mutex> guard(_lock);

    for (auto& item : _pages) {
        ERRORMSG(_("Cache: page %lu was never printed"), item.first);
        delete item.second.page;
        _pageLost = true;
    }
    _pages.clear();
    if (_swapFile != -1)
        close(_swapFile);
    _swapFile = -1;
    return !_pageLost;
}

void registerPage(Page* page)
{
    std::lock_guard<std::mutex> guard(_lock);

    _pages[page->pageNr()] = Entry{page, 0};
    _inMemory++;

    // Too many pages in memory: move the one needed last to disk
    if (_inMemory > CACHESIZE && _swapUsable) {
        auto last = _pages.end();
        for (auto it = _pages.begin(); it != _pages.end(); ++it)
            if (it->second.page && (last == _pages.end() || printedAfter(it->first, last->first)))
                last = it;
        if (!swapOut(last->second)) {
            // The job still prints; it only uses more memory
            _swapUsable = false;
            DEBUGMSG(_("Cannot use a temporary file (%i): keeping all pages in memory"), errno);
        }
    }
    _changed.notify_all();
}

// Called once by each compression thread when it ends. `nr` is 0 if it does not know the
// number of pages, because the document was cut short.
void setNumberOfPages(unsigned long nr)
{
    std::lock_guard<std::mutex> guard(_lock);

    if (nr)
        _numberOfPages = nr;
    if (_threadsLeft)
        _threadsLeft--;
    _changed.notify_all();
}

void setCachePolicy(CachePolicy policy)
{
    std::unique_lock<std::mutex> guard(_lock);

    _policy = policy;
    _lastPage = 0;
    if (policy == EvenDecreasing) {
        // The last page is printed first, so the whole document has to be read
        _changed.wait(guard, [] { return _numberOfPages || !_threadsLeft; });
        if (!_numberOfPages && !_pages.empty())
            _numberOfPages = _pages.rbegin()->first;
        _lastPage = (_numberOfPages & ~1UL) + 2;
    }
}

Page* getNextPage()
{
    std::unique_lock<std::mutex> guard(_lock);

    while (true) {
        unsigned long nr;

        switch (_policy) {
            case EvenDecreasing:
                if (_lastPage > 2) {
                    nr = _lastPage - 2;
                } else {
                    nr = 1;
                    _policy = OddIncreasing;
                }
                break;
            case OddIncreasing:
                nr = _lastPage ? _lastPage + 2 : 1;
                break;
            default:
                nr = _lastPage + 1;
                break;
        }
        _changed.wait(guard, [nr] {
            return _pages.count(nr) || !_threadsLeft || (_numberOfPages && nr > _numberOfPages);
        });
        _lastPage = nr;

        auto it = _pages.find(nr);
        if (it == _pages.end())
            return NULL;                // end of the document

        Entry entry = it->second;
        bool good = entry.page || swapIn(entry);
        _pages.erase(it);
        if (entry.page)
            _inMemory--;
        if (_inMemory == _pages.size())
            _swapEnd = 0;               // nothing left on disk: reuse the file from the start
        if (good)
            return entry.page;

        ERRORMSG(_("Page %lu could not be read back from the temporary file"), nr);
        delete entry.page;
        _pageLost = true;               // makes the job end as failed; go on with the next page
    }
}

#endif /* DISABLE_THREADS */
