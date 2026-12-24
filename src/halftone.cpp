/* See halftone.h. GPL-2.0, see LICENSE. */
#include "halftone.h"

#include <algorithm>
#include <cmath>

// Tiles per side of the pattern. Clusters in different tiles grow in turn, which gives
// enough steps for smooth gradients.
#define TILES 4

// Clusters are CELL * sqrt(2) dots apart
#define CELL 5

static const unsigned char _order[TILES][TILES] = {
    { 0,  8,  2, 10}, {12,  4, 14,  6}, { 3, 11,  1,  9}, {15,  7, 13,  5}};

struct Dot {
    unsigned int x, y;
    double distance, angle;
};

static bool _closer(const Dot& a, const Dot& b)
{
    if (fabs(a.distance - b.distance) > 1e-9)
        return a.distance > b.distance;
    return a.angle < b.angle;
}

Halftone::Halftone()
{
    const unsigned int cell = CELL;
    const unsigned int tile = 2 * cell, clusters = 2 * TILES * TILES;
    std::vector<Dot> dots;

    _size = tile * TILES;
    _rank.resize(_size * _size);

    // Each tile holds two clusters: one around its corner, and the same one again in the middle.
    // The cosines are highest at the clusters' centres and lowest halfway between them.
    for (unsigned int y = 0; y < tile; y++) {
        for (unsigned int x = 0; x < tile; x++) {
            int dx = x < cell ? (int)x : (int)x - (int)tile;
            int dy = y < cell ? (int)y : (int)y - (int)tile;
            int reach = abs(dx) + abs(dy);
            // Dots halfway between the two centres go to one of them, never both
            bool corner = reach < (int)cell || (reach == (int)cell && dy < 0);
            if (!corner)
                continue;
            Dot dot = {x, y, cos(2 * M_PI * (dx + dy) / tile) + cos(2 * M_PI * (dx - dy) / tile),
                atan2(dy, dx)};
            dots.push_back(dot);
        }
    }
    std::sort(dots.begin(), dots.end(), _closer);

    for (unsigned int n = 0; n < dots.size(); n++) {
        for (unsigned int ty = 0; ty < TILES; ty++) {
            for (unsigned int tx = 0; tx < TILES; tx++) {
                for (unsigned int middle = 0; middle < 2; middle++) {
                    unsigned int x = (tx * tile + dots[n].x + middle * cell) % _size;
                    unsigned int y = (ty * tile + dots[n].y + middle * cell) % _size;
                    _rank[y * _size + x] = n * clusters + middle * TILES * TILES + _order[ty][tx];
                }
            }
        }
    }

    for (unsigned int grey = 0; grey < 256; grey++) {
        // Toner spread very nearly cancels the curve of sRGB. Measured on paper, 5, 10, 20, 30,
        // 40, 50, 60 and 70% of the dots look like 19, 31, 46, 59, 71, 80, 87 and 93% toner.
        double share = pow(1 - grey / 255., 1.1);
        _black[grey] = (unsigned short)floor(share * _rank.size() + 0.5);
    }
}

void Halftone::row(const unsigned char* grey, unsigned long width, unsigned long y,
    unsigned char* bits) const
{
    const unsigned short* rank = &_rank[(y % _size) * _size];
    unsigned int column = 0;

    for (unsigned long x = 0; x < width; x += 8) {
        unsigned char byte = 0;
        for (unsigned int bit = 0; bit < 8 && x + bit < width; bit++) {
            if (rank[column] < _black[grey[x + bit]])
                byte |= 0x80 >> bit;
            if (++column == _size)
                column = 0;
        }
        *bits++ = byte;
    }
}

/* vim: set expandtab tabstop=4 shiftwidth=4 smarttab tw=80 cin enc=utf8: */
