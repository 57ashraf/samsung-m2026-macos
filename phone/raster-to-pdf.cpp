// Turns the page images that phones send (Apple Raster "URF" and PWG Raster) into a PDF, because
// macOS can make these formats but not print them. Usage: raster-to-pdf IN OUT.pdf
// The input comes from the network: anything unusual or cut short is refused.
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <CoreGraphics/CoreGraphics.h>
#include <cups/raster.h>

static void refuse(const char *why) {
    fprintf(stderr, "raster-to-pdf: %s\n", why);
    exit(1);
}

int main(int argc, char **argv) {
    if (argc != 3) refuse("usage: raster-to-pdf IN OUT.pdf");
    int file = open(argv[1], O_RDONLY);
    if (file < 0) refuse("cannot open the file");
    cups_raster_t *raster = cupsRasterOpen(file, CUPS_RASTER_READ);
    if (!raster) refuse("not a page image");

    CFURLRef out = CFURLCreateFromFileSystemRepresentation(nullptr, (const UInt8 *)argv[2], strlen(argv[2]), false);
    CGContextRef pdf = out ? CGPDFContextCreateWithURL(out, nullptr, nullptr) : nullptr;
    if (!pdf) refuse("cannot write the PDF");
    CGColorSpaceRef grey = CGColorSpaceCreateWithName(kCGColorSpaceGenericGrayGamma2_2);
    CGColorSpaceRef srgb = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
    CGColorSpaceRef adobe = CGColorSpaceCreateWithName(kCGColorSpaceAdobeRGB1998);

    int pages = 0;
    cups_page_header2_t h;
    for (; cupsRasterReadHeader2(raster, &h); pages++) {
        CGColorSpaceRef colours = nullptr;
        bool inverted = false;                  // 0 means white
        size_t channels = 1;
        switch (h.cupsColorSpace) {
        case CUPS_CSPACE_W: case CUPS_CSPACE_SW: colours = grey; break;
        case CUPS_CSPACE_K: colours = grey; inverted = true; break;
        case CUPS_CSPACE_RGB: case CUPS_CSPACE_SRGB: colours = srgb; channels = 3; break;
        case CUPS_CSPACE_ADOBERGB: colours = adobe; channels = 3; break;
        default: refuse("unknown colours");
        }
        size_t width = h.cupsWidth, height = h.cupsHeight, depth = h.cupsBitsPerColor;
        double across = h.HWResolution[0], down = h.HWResolution[1];
        if (h.cupsColorOrder != CUPS_ORDER_CHUNKED || h.cupsBitsPerPixel != depth * channels ||
            (depth != 8 && !(depth == 1 && channels == 1)))
            refuse("unknown pixels");
        // The longest paper is Legal, 14 inches. This also keeps a page under 600 MB.
        if (across < 72 || down < 72 || across > 1200 || down > 1200 || !width || !height ||
            width > 9 * across || height > 15 * down)
            refuse("unusual page size");
        size_t line = (width * depth * channels + 7) / 8;
        if (h.cupsBytesPerLine != line) refuse("damaged page");

        CFMutableDataRef pixels = CFDataCreateMutable(nullptr, 0);      // kept by macOS while it needs it
        CFDataSetLength(pixels, line * height);
        unsigned char *bytes = CFDataGetMutableBytePtr(pixels);
        if (!bytes) refuse("not enough memory");
        for (size_t y = 0; y < height; y++)
            if (cupsRasterReadPixels(raster, bytes + y * line, line) != line) refuse("cut short");

        const CGFloat flip[] = {1, 0};
        CGDataProviderRef data = CGDataProviderCreateWithCFData(pixels);
        CGImageRef image = CGImageCreate(width, height, depth, depth * channels, line, colours,
                                         kCGImageAlphaNone | kCGBitmapByteOrderDefault, data,
                                         inverted ? flip : nullptr, false, kCGRenderingIntentDefault);
        if (!image) refuse("macOS cannot read the page");
        CGRect page = CGRectMake(0, 0, width * 72 / across, height * 72 / down);
        CGContextBeginPage(pdf, &page);
        CGContextDrawImage(pdf, page, image);
        CGContextEndPage(pdf);
        CGImageRelease(image);
        CGDataProviderRelease(data);
        CFRelease(pixels);
    }
    if (!pages) refuse("no pages");
    CGPDFContextClose(pdf);
    CGContextRelease(pdf);
    return 0;
}
