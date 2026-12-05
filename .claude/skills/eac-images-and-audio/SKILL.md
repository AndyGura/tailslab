---
name: eac-images-and-audio
description: "Use when working on EA formats shared by many games: SHPI / FSH images (`EacImage`: attached blocks, mipmaps, hot spots, indexed PNG export, PNG and folder import, conversion to 8Bit), EA sound banks `BNKl` (NFS2-NFS6), music (`1SNh` ASF, `SCHl` streams `.ASF` / `.MUS`, `PFDx` `.MAP` / `.lin` maps)."
---

# EA formats shared by many games: SHPI images, sound banks, music

> Keep this file in sync with the codebase: if something here is wrong, stale, or missing, fix it
> as part of your change. Describe only the current state, dry and reference-like — never
> change-log prose ("used to be X", "was migrated", "no longer exists"). If something's gone,
> remove its mention instead of noting its removal.

Related skills: `tnfs-pc-formats` (TNFS `.BNK` banks, CFM textures and `car_colors.json`), `tnfs-console-formats` (PSX
images and sound banks).

## SHPI images (`EacImage`, `resources/eac/bitmaps.py`, all games up to NFS6)

- Bytes 1..3 of an image (`next_offset`), and of every block attached to it, link to the next attached block (0 in the
  last): palette (0x22/0x24/0x29/0x2A/0x2D), hot spots (0x7C, `ShpiHotSpots`), text (0x6F), NFS6 0x69 / 0x70 (unparsed,
  kept as raw bytes). Never a block size. The parser follows the links (`chained_block_criteria`), `write` relinks the
  parsed blocks (`_link_chained_blocks`); the `next_offset` fields are programmatic only for the GUI to show them
  read-only. NFS6 0x69 / 0x70 blocks stay in the entry's `post_offset_payload`: an image linking to one without a
  parsed block first has `pad` (empty when the block follows the pixels), and `write` points `next_offset` past the
  pixels + `pad`, so the link survives a size change. TNFS has negative offsets (to `!PAL`) and garbage in some CFM /
  FAM textures without attached blocks: no `pad`, written as read.
- Mipmaps exist only in NFS5: the 4 high bits of `position.y` hold the level count (always the full chain), each level
  is padded with zeros to 16 bytes. `write` sets the count from `mipmaps`.
- Hot spots: TNFS reads them only in the dashboard loader (`dash`, `tach`, `sped`, `gate` of `DASH/*DH|DL.FSH`, it hangs
  without them); point + `pivot` is the pixel of the bitmap. The GUI's image editor draws them over the image
  (`ImageViewerComponent.overlays`, toggled in its viewport toolbar).
- PNG export: 8Bit images (with their mipmaps; also NFSU P8 textures) are saved as indexed PNGs
  (`ImageSerializer.to_png_image` / `indexed_image` / `save_png`): pixels keep their indexes (duplicate colours are not
  merged), PLTE / tRNS hold the palette the image is exported with (`_get_palette_colors`: CFM light colours, the
  transparent last colour), cut after the last index used, so they decode to the RGBA of `to_image`, bytes under alpha
  0 included. Every other format stays RGBA. `to_image` is always RGBA: code that composes, tints or measures images
  uses it, or `.convert('RGBA')` on a PNG it reads back (each image has its own palette). Blender embeds the PNG bytes
  in GLBs as they are. Import converts any PNG to RGBA first.
- PNG import over an image (`ImageSerializer.deserialize` with the image's id) replaces its pixels only: format,
  position, pivot, hot spots, text and palettes stay, 8Bit pixels take the index of their color in the palette the
  image is exported with (the same index where unchanged, else the first exact, else the nearest; a CFM's 250..254 by
  exact color only), mipmaps are made again when the pixels change. Re-importing its own export keeps every game file
  byte-exact. New images come in as 32-bit: `ImageSerializer.new_image_data`, used by SHPI folder import and by the
  archive list's "Import from disk" (`SerializationAPI.new_images_from_files`, several files, one undoable change).
- SHPI folder import (`ShpiArchiveSerializer.deserialize`, not CFM: those go through `car_colors.json`) merges into the
  loaded SHPI: files match items by the names the export gives them (`export_file_names`: escaped name, `0`, `1`...
  appended to a name taken ignoring case, as Windows / macOS file systems would merge them). A matching image replaces
  the pixels as above, a `.pal.txt` the palette, another image file is a new 32-bit item at the end; items without a
  file stay, other files (`skipped.txt`, `.bin`, `spherical.png`, `_mm_n` levels) are ignored. Exporting every game
  SHPI and importing the folder back keeps every file byte-exact. `deserialize_resource` returns the importer's
  `deserialize_report`, shown in a snackbar.
- SHPI "Convert all images to 8Bit" (`ShpiBlock.action_convert_to_8bit`): the images as they look (`to_image`)
  quantized onto one palette, which replaces the palette the images use (`_get_palette_from_shpi`, by the names of
  `SHPI_PALETTE_NAMES` in order: some TNFS FAM horizons have both `!PAL` and `!pal`) in place, or is added at the end
  (NFS2 tracks pick textures by index); images drop their own palettes, mipmaps are made again, other items stay.
  Refused for CFM textures (lights at 250..254) and for 8Bit images without a palette in the file (NFS2 PAUSE).
- Changes the backend makes (imports, custom actions) reach the GUI diffed: entries added to an archive as
  `array_insert`, the rest as `set`; the GUI skips changes inside lazy parts it has not loaded (they come from the
  backend, with the change, when shown), except values an unloaded part already shows (an archive entry's alias).

## EA sound banks of NFS2-NFS6 (BNKl)

- `EaSoundBank` (`resources/eac/archives`, magic `BNKl`, versions 2/4/5) holds a slot table of `EaSoundPatch` "PT"
  headers (tag list, `resources/eac/audios.py`) and the wave data. The loader picks it by magic before the TNFS `.BNK`
  rule; it is also a BIGF item (NFS3 `car.viv` `car.bnk`, `ocar.bnk`, `ocard.bnk`, `scar.bnk`; NFS4 `careng.bnk`...).
  Patch tags are written back in place, so a tag value can change but not its length; wave data is not editable.
- A patch can have several layers (tag 0xFE between them), each with its own settings and wave data: NFS3 player
  engines layer a stereo sample with a short mono loop.
- Codecs: 16-bit PCM, EA-XA v1 (`codec` 7) and v2, signed 8-bit PCM (`library/utils/audio_ea_xa_codec.py`; the EA-XA
  decoder matches the 8-bit PCM copies NFS5 keeps of the same samples). EA MicroTalk (`codec` 9, NFS3/NFS4 speech) is
  not decoded: those layers go to the bank's `skipped.txt`.
- Output: one folder per bank, `0x<index>.wav` + `0x<index>.meta.json` (`0x<index>_layer_<n>` for the next layers)
  with `loop`, `loop_start_time_ms`, `loop_end_time_ms` and the layer's named tags (`volume`, `pan`, `priority`,
  `bend_range_semitones`, `random_detune_range`...). Default sampling rate is 22050.
- Car banks: 0 and 1 engine loops, 2 gear shift (one-shot, random detune 200-250), 3 horn (loop). Opponent banks
  have the engine and the horn only: NFS2 `O<car>.BNK` in 0 and 1 (2-slot table), NFS3 `ocar.bnk` / NFS4
  `ocareng.bnk` in 0 and 3. `GEN.BNK` (NFS2 SE, NFS3) seems to keep TNFS collision bank indices: hits
  0x1d-0x25 (one-shots with random detune 250-300), loops 0x28 (scrape?), 0x29 (wind?), 0x2a-0x2d (tyre squeal?),
  0x2e (gravel?). Picked by signal analysis, not confirmed by game code or by ear.

## Music (TNFS `1SNh`, NFS2-NFS6 `SCHl` streams, `PFDx` maps)

- TNFS SE `FRONTEND/MUSIC/*.ASF` / `*.AS4` (`1SNh`) = `AsfAudio`: FFmpeg converts the file by its path
  (`FfmpegSupportedAudioSerializer`), the meta loop from the header as for EACS samples (`eacs_loop_meta`:
  `repeat_loop_length` samples from `repeat_loop_beginning`, the end their last one, as the TNFS DOS mixer plays them,
  0xa6c1a; the game's stream player ignores these fields and loops at the `1SNl` chunk). `CREDITS.ASF` has 1.75 MB of junk after its end block.
- `SCHl` files hold EA audio streams: `EaAudioStreams` (`resources/eac/audios.py`), an array of `EaAudioStream`
  (header chunk with an `EaSoundPatch`, then the SCCl / SCDl / SCLl / SCEl chunks as raw bytes, then padding up to the
  next `SCHl`). The loader picks it for a `SCHl` file whose first chunks are all audio ones
  (`is_ea_audio_stream`), else `FfmpegSupportedVideo` (NFS2 SE `.DCT` movies interleave `mTCD` chunks). It is also a
  `BigfBlock` item block. Files: NFS2 / NFS2 SE `GAMEDATA/AUDIO/PC/*.ASF` (a song, loop in the header) and `*.MUS`
  (interactive music, one stream per `.MAP` node, streams aligned to 4 bytes), NFS3 `GameData/Audio/pc/*.mus`
  (`<track>rock` / `<track>tech` race music, `show1`..`show7` menus), NFS4 `Data/Audio/MUSIC/*.ASF`
  (`GAME*` race, `MENU*`, `GARAGE1`, `SHOW`, `CREDITS`; stereo EA-XA, no loop), NFS5 `GameData/Music/zzzymus.viv`
  (28 songs, items without extension), NFS6 `audio/music/*.asf` (names in `music.ini`), NFS6 `radio.viv` speech (EA
  MicroTalk `codec_2` 4: FFmpeg can't decode it, goes to `skipped.txt`).
- `EaAudioStreamsSerializer` decodes every stream with FFmpeg (`-f ea` from stdin to s16le at the header's channels /
  rate), but 16-bit PCM ones (v0 header without `codec`: NFS3 `show1`, `show3`, `show4`, `show5`, `show7`; FFmpeg's
  EA demuxer refuses them), which `ea_audio_stream_pcm16` reads from the SCDl chunks (4-byte sample count, then the
  samples, channels interleaved). One stream: `<name>.wav` + `.meta.json` (`loop`, `loop_start_time_ms`, `loop_end_time_ms`). More streams: a
  folder with `<node>.wav` + `.meta.json` per stream (node index of the map of the same name, any case, found next
  to a top-level `.MUS`; file order without one) and `playthrough.wav` + `.meta.json` (`map`, `nodes`, `state_value`,
  loop): the map is the `.lin` (NFS3, the linear song) when there is one, else the `.MAP`;
  the nodes from `start_node` following the branches matching state value 50, up to the first node played again (loop
  start) or an end node. `is_dir` is a method (depends on the stream count).
- `.MAP` / NFS3 `.lin` = `EaMusicMap` ("PFDx" v0/1, big endian, layout from vgmstream `ea_schl_map_mpf_mus.c`): 12-byte header
  (version, start node, node count, events per section, 3 zeros, section count), 28-byte nodes (section, branch
  count, FF FF, 8 branch slots of min value / max value / next node: the state value 0..100 the game sets picks the
  next node), the events table (section x event = node to jump to), the stream offset of each node in the `.MUS`.
  NFS3 `.lin` maps have the `.map`'s stream offsets, one 0..100
  branch per node and a start node of their own. Converted to JSON. The meaning of the state value and of the events is not known.
