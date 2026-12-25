# Room and subwoofer planner

## Review the main speakers and decay

In **Room planner → Room review…**, select **Main speaker placement**.
The first row keeps your starting sketch. The rows below compare up to
24 alternatives. Move the two monitors towards or away from their side
walls together, change their common front gap, or combine the two.
Offsets are 0, 10 or 20 cm in either direction. Other inputs, including
the optional subwoofer, stay fixed.

Each row shows the horizontal angle between monitors, path timing difference
at the main seat and the standard deviation of the predicted level at 161
log-spaced frequencies from 40 to 200 Hz. The three positions are the seat
and points 20 cm to either side. Alternatives are ranked by the largest
of those three deviations. Compare individual seats before choosing
**Preview in planner**. It pins the old layout as a reference. Closing
without this action leaves the plan alone.

The comparison requires the seat between the two mains and behind their
front line, three valid listening positions and 30 cm between source
centres. It screens out alternatives more than 10° away from 60° or
over 0.15 ms off centre unless the starting layout is already further off
in that metric. In that case the alternative must be no worse on it.
These are search constraints for the sketch. Check cabinet clearance,
directivity, furniture and the actual response independently.

**Decay estimates** works even without a sketch. Try the 420 ms linear
example in Demo or open a full room session. This tab reads the saved
broadband reverse-integrated energy from 0 to 500 ms. EDT fits 0 to
−10 dB, T20 fits −5 to −25 dB and T30 fits −5 to −35 dB. Each result
extrapolates its fitted slope to a 60 dB fall. R² describes the fit
within that interval only.

The screen requires an unflagged take passing the [signal checks](MEASUREMENTS.md#check-repeatability-and-channel-matching),
a falling curve, 5 dB of extra
range beyond the fit, at least 11 one-millisecond samples, endpoints
within 1 dB of the requested levels, no step over 3 dB inside the fit
and R² of at least 0.97. A dash means no estimate. An estimate can still
be biased by noise or a short recording. Treat it as a comparison aid.
Use **Export CSV…** on either tab to save the displayed table. No
microphone, playback, discovery or speaker control starts here.

To compare two subwoofers or see how a crossover affects five listening positions, open your saved layout in [Bass management](BASS.md). Save the comparison as a new workspace to keep the original layout.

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

## Rank subwoofer alignments

1. Select **Include sub → Optimise sub…**. The current room sketch is the gold reference. Start with **Seat ± 0.20 m** to compare the listening position and two adjacent points. Use 0 m for one seat. If an extra point is outside the room or too close to a source, reduce the offset.
2. Select a row and switch between **Main seat**, **Left** and **Right**. The plot compares the selected candidate with the original plan at that seat. Check the worst seat as well as the overall score. Turn off **Compare front positions** to keep the original subwoofer location.
3. Choose **Use in planner** to place that candidate in the virtual room. The original plan becomes the reference and the main seat stays in place. **Cancel** leaves the sketch alone. Use the planner's **Save…** to keep a candidate. No settings are sent to the subwoofer.

![Predicted response, ranked alignments and a comparison against the current room sketch](../assets/alignment-140.png)

The search includes the current values, LR4 crossovers at 60, 70, 80, 90 and 100 Hz, gains from −6 to +6 dB in 3 dB increments, 0 to 10 ms delay in 0.5 ms steps, and both polarities. The optional front positions are at 25%, 50% and 75% of the room width and 10% of its length. The search skips locations too close to a listener.

For each seat the planner computes RMS deviation from the direct pair reference at 121 logarithmically spaced frequencies from 30 to 160 Hz. It gives equal weight to the mean and the worst seat RMS. Lower scores are better. The shortlist keeps the best candidate at each location, then fills the remaining places by score. These predictions depend on the idealised model below. Measure before choosing physical settings.

## Interpreting the simulation

- **Path lengths and arrival** use straight lines and 343 m/s. The first front-wall opposition is half the speed of sound divided by the extra reflected path. It is a phase relationship, so the depth of the dip depends on reflection strength. See [Genelec’s monitor placement guidance](https://www.genelec.com/monitor-setup).
- **Green and gold curves** are relative sound pressure from two coherent, ideal point sources carrying the same signal. Each includes its direct path and one image per wall, floor and ceiling with a common pressure reflection coefficient from 0 to 0.9. Each path has inverse-distance attenuation. Each layout uses its own direct, time-aligned pair as the 0 dB reference. The graph shows −24 to +12 dB and CSV retains deeper dips down to −100 dB. It cannot predict absolute SPL.
- **LR4** uses complementary fourth-order Linkwitz–Riley high-pass and low-pass magnitudes. Both branches share the same ideal phase before propagation. Frequency, subwoofer polarity, relative subwoofer level and additional subwoofer delay affect the sum. The source gains are relative to a combined pair at equal distance. See [Linkwitz’s crossover notes](https://www.linkwitzlab.com/crossovers.htm).
- **Modes** use the rigid rectangular room equation with non-negative integer indices. One nonzero index means axial, two tangential and three oblique. Seat coupling is the absolute mode shape at the listener multiplied by the larger absolute mode shape at either main speaker. It excludes the subwoofer and does not measure decay. See [Collins, chapter 2, equation 2.18](https://vtechworks.lib.vt.edu/server/api/core/bitstreams/34352cf4-c401-416c-9f04-cff87238736b/content#page=31).

The mode table and response plot are independent models. The plot excludes repeated reflections, speaker directivity, port behaviour, furnishings and real filter responses. Use the results to select positions to investigate. Verify any improvement with [repeat measurements](MEASUREMENTS.md).
