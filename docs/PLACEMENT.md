# Room and subwoofer planner

Open **Tools → Analysis & calibration → Room planner**. This tab runs entirely on geometry and generated data. It makes no monitor, sound card or microphone requests. **S** marks an optional simulated subwoofer. It does not require an ADAM subwoofer or change its settings.

![Top view of a 4 by 5 metre room and two predicted response curves](../assets/room-planner.png)

## Compare a seating change

1. Set the inside width, length and height in metres. The front wall is the one behind the speakers. The origin is its left corner at floor level. X increases to the right, Y toward the rear and Z upward.
2. Enter the distances from the left and right acoustic centres to their respective side walls. The two speakers share a front gap and tweeter height. Enter the seat coordinates and ear height. Invalid positions disable export and clear the prediction.
3. Select **Set reference**. Move **Seat Y** by 0.20 m. The gold curve keeps the previous layout and the green curve follows the new one. Compare changes over a range of frequencies. **Clear** removes the reference.
4. Set **Reflection** to zero to isolate the direct paths. On the centre line, an otherwise symmetric pair produces a flat reference. Restore a small value to see how changing a boundary distance can shift a dip.
5. Check the first rows of the mode table. In the default 5 m long room the first length mode is 34.3 Hz. At the centre of the room the ideal pressure for that mode is zero. Moving away changes the estimated coupling without changing the frequency.
6. Select **Include sub**. Try 80 Hz, adjust subwoofer position, level and delay, then compare **Invert sub** on and off. In this model a 6.25 ms delay shifts phase by half a turn at 80 Hz. The best real settings depend on independent measurements of the actual equipment and room.

**Save…** writes the current layout to a local JSON file. **Open…** loads a layout into the current view while keeping any pinned reference. Save each layout separately if you want both after restarting. **Export CSV…** writes 361 log-spaced points from 20 to 300 Hz, including the reference column when available.

## Interpreting the simulation

- **Path lengths and arrival** use straight lines and 343 m/s. The first front-wall opposition is half the speed of sound divided by the extra reflected path. It is a phase relationship, so the depth of the dip depends on reflection strength. See [Genelec’s monitor placement guidance](https://www.genelec.com/monitor-setup).
- **Green and gold curves** are relative sound pressure from two coherent, ideal point sources carrying the same signal. Each includes its direct path and one image per wall, floor and ceiling with a common pressure reflection coefficient from 0 to 0.9. Each path has inverse-distance attenuation. Each layout uses its own direct, time-aligned pair as the 0 dB reference. The graph shows −24 to +12 dB and CSV retains deeper dips down to −100 dB. It cannot predict absolute SPL.
- **LR4** uses complementary fourth-order Linkwitz–Riley high-pass and low-pass magnitudes. Both branches share the same ideal phase before propagation. Frequency, subwoofer polarity, relative subwoofer level and additional subwoofer delay affect the sum. The source gains are relative to a combined pair at equal distance. See [Linkwitz’s crossover notes](https://www.linkwitzlab.com/crossovers.htm).
- **Modes** use the rigid rectangular room equation with non-negative integer indices. One nonzero index means axial, two tangential and three oblique. Seat coupling is the absolute mode shape at the listener multiplied by the larger absolute mode shape at either main speaker. It excludes the subwoofer and does not measure decay. See [Collins, chapter 2, equation 2.18](https://vtechworks.lib.vt.edu/server/api/core/bitstreams/34352cf4-c401-416c-9f04-cff87238736b/content#page=31).

The mode table and response plot are independent models. The plot excludes repeated reflections, speaker directivity, port behaviour, furnishings and real filter responses. Use the results to select positions to investigate. Verify any improvement with [repeat measurements](MEASUREMENTS.md).
