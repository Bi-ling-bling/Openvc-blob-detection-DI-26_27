#pragma once

// 33 motor revolutions per output revolution; driver microstepping is unchanged.
const int STEPS_PER_REV = 3200;  // Motor shaft, not gearbox output.
const long GEAR_REDUCTION = 33L;
const long OUTPUT_STEPS_PER_REV = STEPS_PER_REV * GEAR_REDUCTION;
const long STEPS_PER_QUADRANT = OUTPUT_STEPS_PER_REV / 4L;
const long JOG_PULSES = 40L * GEAR_REDUCTION;  // 4.5 degrees at the output.

// Shared by the sketch and native tests. Positive ties (180 degrees) are fixed.
inline long normalizedPosition(long position) {
  long result = position % OUTPUT_STEPS_PER_REV;
  return result < 0 ? result + OUTPUT_STEPS_PER_REV : result;
}

inline long shortestDelta(long position, int quadrant) {
  long delta = normalizedPosition((quadrant - 1) * STEPS_PER_QUADRANT - normalizedPosition(position));
  return delta > OUTPUT_STEPS_PER_REV / 2L ? delta - OUTPUT_STEPS_PER_REV : delta;
}
