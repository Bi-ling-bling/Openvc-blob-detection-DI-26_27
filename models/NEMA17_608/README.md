# NEMA 17 planetary drive • 608

**608 conversion.** Use the bearing cover, carrier spindle, inner spacer and output flange from this folder together. Replace the center screw and washer as listed below. Both seats are Ø22 × 7 on an Ø8 journal. Standard 608-ZZ and 608-2RS share this envelope. Check the seal clears the Ø11 shoulders. The smaller spindle needs load testing before use.
[Assembly STEP](NEMA17_608.step) · [Individual STEP files](Individual_STEP/) · [Printable STL files](STL/) · [Design and assembly report](Design_report.pdf) · [Board template at 1:1](Board_template_1to1.pdf)

## Shopping list for one 4:1 drive

All dimensions are in millimeters. The fasteners use metric threads. The quantities below include board mounting and exclude spares. The assembly models the drive up to the output flange. The rear plate and board hardware install separately.

| Qty | Purchase | Specification | Use |
|---:|---|---|---|
| 1 | NEMA 17 stepper | 17HS19-2004S1, Ø5 D shaft, 24 projection, 31 square hole pattern | Input |
| 2 | Sealed ball bearings | 608-2RS, 8 × 22 × 7 | Output spindle |
| 4 | Socket head screws | M3 × 0.5 × 6, check 4.2 usable motor thread depth | Motor to deck |
| 8 | Flat head machine screws | M4 × 0.7 × 12, 90° countersink, Ø8 head | Rail ends |
| 4 | Socket head screws | M4 × 0.7 × 40 | Housing through bolts |
| 4 | Precision shoulder screws | Ø4 × 10 smooth shoulder, M3 × 0.5 × 6 threaded tip, Ø7 × 3 head | Planet axles |
| 1 | Socket head screw | M4 × 0.7 × 14 | Output flange retainer |
| 1 | Large M4 washer | Ø12 OD, Ø4.3 ID, 1 thick | Flange retainer |
| 4 | Machine screws | M4 × 0.7, length per board stack below | Foot to backing plate |
| 8 | M4 locking nuts | M4 × 0.7, 7 across flats, 5 high | 4 housing, 4 board |
| 12 | M4 flat washers | Ø9 OD, Ø4.3 ID, 0.8 thick | 4 housing, 8 board |
| 4 | Rigid compression sleeves | Ø4.5 clearance inside, length to suit board, match board holes to sleeve OD | Prevent cork compression |
| 1 | Rigidly supported corkboard | Allow space for the 106 × 78 foot, cable exit and rear access | Mounting surface |

**Board screws.** Measure the stack between plates. Add 5 for the foot, 3 for the backing plate, 1.6 for two washers, 5 for the nut and at least 1.4 for two exposed threads. Choose the next suitable standard under-head length at or above **board stack + 16 mm**. Verify the locking insert engages and check rear clearance. The board fasteners use a 92 × 60 pattern. Check the template's 100 mm scale bar before marking.

## Order from a machine shop or make from stock

Use the matching files in Individual_STEP. STL copies of these parts are for checking fit. Use metal for the working build.

| Qty | Part | Order specification |
|---:|---|---|
| 1 | Carrier_spindle | One-piece spindle and carrier, Ø8 bearing journal, Ø7 D end, four M3 × 0.5 planet taps and one M4 × 0.7 axial tap |
| 4 | Rail_1 | Ø10 × 52 posts, M4 × 0.7 tapped 12 deep at both ends |
| 1 | Inner_spacer | Precision sleeve, Ø11 OD, Ø8.2 ID, 8 long. Match to actual bearing shoulder spacing |
| 1 | Backing_plate | Aluminum, 106 × 78 × 3 with four Ø4.5 holes |

## Print quantities and supplies

Use millimeters and 100% scale. Quantities count finished parts. Slice the full quantities to estimate filament including supports and trial fits. The single planet file supplies all four positions.

| Qty | STL stem | Suggested prototype material |
|---:|---|---|
| 1 | Board_foot | PETG |
| 1 | Motor_deck | PETG or ASA |
| 1 | Fixed_ring_54T | Nylon or PETG |
| 1 | Bearing_cover | PETG or ASA |
| 1 | Sun_18T | Nylon or PETG |
| 4 | Planet_1_18T | Nylon or PETG |
| 1 | Sun_spacer | Low-friction nylon or machined acetal |
| 1 | Output_flange | PETG, finish the four M4 mounting holes as described below |
| 1 optional | flat_circle_16_5in | Separate 419.1 mm disk with 16 cups, PLA or PETG. Check bed size |

**Thread preparation.** The CAD uses smooth nominal thread diameters. For tapped holes, change the bores to suit the tap before printing or machining. Typical coarse cutting tap drills are Ø2.5 for M3 and Ø3.3 for M4. The modeled Ø4 flange holes are already too large to tap M4 directly. Size any insert pockets to the selected insert instead. Check bearing seat tolerances against the bearing supplier's data.

**Workshop supplies if needed.** Obtain one small tube of plastic-compatible gear grease, thread retention suitable for metal pin threads, metric hex keys, calipers and the appropriate taps and drill bits if making threaded parts yourself.

**Separate disk.** The disk STEP is [here](../flat_circle_16_5in.step). It needs a mounting interface before attachment. The flange has four M4 locations on a Ø48 circle and needs central relief for the retainer. Disk attachment screw length depends on that interface. Motor electronics and power supply are outside this mechanical parts list.

The report covers assembly order, clearance checks and prototype limitations. Confirm fits and test under a controlled load before use.
