/*
 * halftone: part of the Samsung M2026 driver for macOS. GPL-2.0, see LICENSE.
 *
 * Turns 8-bit grey rows into black dots for the printer.
 *
 * macOS's own 1-bit output scatters single dots. Toner spreads a little around each one, so on
 * an M2026 a 30% grey came out almost black. Here the dots grow in round clusters on a 45 degree
 * grid, 85 to the inch, and a tone curve makes up for the spread that is left. Cluster size and
 * curve were chosen from a test sheet printed on an M2026 (toner density 3, plain paper).
 */
#ifndef _HALFTONE_H_
#define _HALFTONE_H_

#include <vector>

class Halftone
{
    public:
        Halftone();

        // grey: 0 black to 255 white (sRGB). bits: 1 is black, most significant bit first.
        void row(const unsigned char* grey, unsigned long width, unsigned long y,
            unsigned char* bits) const;

    private:
        unsigned int _size;                     // the pattern repeats every _size dots
        std::vector<unsigned short> _rank;      // when each dot of the pattern turns black
        unsigned short _black[256];             // how many of them are black for each grey
};

#endif /* _HALFTONE_H_ */
