# Project library

Open **Tools → Project library…** on Windows, macOS or Linux. The library works offline with files you select. It does not search disks, discover monitors, record audio or start services.

## Try a two-version comparison

1. Enable Demo in Settings. Open the library and choose **Example** once. The library keeps the example even after the application closes. It contains a virtual bass layout, a synthetic Guided survey and a Studio project.
2. Select **Desk bass**. Open **Versions** to see the original layout and the 100 Hz alternative.
3. On **Compare**, choose the two revisions and press **Compare**. Look for the crossover changing from 80 to 100 Hz. The plot compares compatible curves. Use **Save CSV…** for the changed fields. Review names before sharing.
4. On **Calibration**, choose **Review history**. The most recent two revisions and the latest saved copy of each linked item contribute to the review. The example highlights a crossover change. Repeat a measurement if its room or setup no longer matches. No acoustic benefit has been measured.
5. On **Archive**, export the default report, then inspect it. It has a checksum and a summary, with no restorable project files. Choose **Include restorable files** for a backup under a different name.

## Collect and find files

Choose **Add file…** and select a local JSON file. The original remains where it is. The library validates it and keeps a separate copy. Use **Edit details…** to set the title, tags or favourite status. Filter by type or model, search by title or tag, and use **Reset** to clear filters. Preview plots are small visual aids. Use the original analysis tool for precise curve values.

| File | What to review |
| --- | --- |
| [Studio](PROJECTS.md) | Rooms, pair identities, scenes, cues and calibration history |
| [EQ](EQ.md) | Response curves, target and planning settings |
| [Bass](BASS.md) | Layouts, virtual subs and crossovers |
| [Survey](SURVEY.md) | Derived readings, stage, origin and warnings |
| [Stereo preset](PRESETS.md) or single backup | Saved settings and channel-specific changes |

Use **Link item…** on Calibration to associate related evidence. Choose the right pair and room yourself. Two A7V pairs can have the same model. A link expresses your choice, without proving that recordings share a time reference or microphone position. An unavailable value is distinct from zero. Simulations and predictions stay separate from observed data. **Unlink** removes the association and keeps the item.

## Checkpoints and recovery

The first import captures **Original**. Use **Refresh** to check the catalog. Select a file to check its source. **Checkpoint** records the linked file under a name you choose. Use **From file…** to bring a compatible edited file into the same history and point future checkpoints to it. To follow a moved, unchanged file choose **Relink…**. A changed file needs a new version. The library does not silently import background edits.

- **Restore as copy…** verifies a revision and writes a new JSON file. Open it with its original tool. A Studio timeline opens stopped. Restoring a file sends no settings to a monitor.
- **Duplicate** creates a new independent library item. Use this before exploring a different version history.
- **Prune older…** removes earlier history after confirmation. Save any important revisions separately first.
- **Rebuild index…** recreates the search index from the local catalog. It cannot reconstruct a lost catalog or a damaged original from its checksum. Keep independent backups.
- Unsaved edits in the [Studio project editor](PROJECTS.md) use a separate local recovery draft. Save a named project for a permanent file.

The library holds up to 10,000 entries and 1,000 stored versions per entry. Identical file contents can share storage. One entry can link directly to 32 others. Each source format retains its own size and validation limits.

## Transfer to another computer

The default archive is a report with controlled summaries. It excludes source files, titles, paths, tags, notes and raw measurements. A **full archive** includes the latest selected file and the latest file for each direct link, together with their titles. It can include user names, room labels and measurement details inside the files. It omits previous revisions, further links, local source paths, tags and favourite state. To transfer a specific older version, duplicate it first.

Use **Inspect archive…** to check the file before choosing **Import copies**. The library checks the previewed file again, validates all members and creates independent entries together. No existing item is replaced. Files inside the archive total at most 128 MiB. Checksums can detect damage. They cannot establish who created a file. Only open full archives from a trusted source.

[Verification](TESTING.md#project-library-verification) · [Results](VALIDATION-v2.4.0.csv)
