# Song converter

The Music tab runs these to turn a song into the game's own format, EALayer3.

- `sx.exe` is Sound eXchange 6.00, © Electronic Arts, which shared it with modders. It isn't covered by this repository's license.
- `libmp3lame.dll` is the [LAME](https://lame.sourceforge.io) MP3 encoder that came with it, under the LGPL (`LGPL-2.txt`). LAME's source code is at https://sourceforge.net/projects/lame/files/lame/. You can put another build of it here.
- `libatrac9.dll` is a small stand-in made from `libatrac9.c`. Sound eXchange won't start without a file by that name, but songs don't use it. Sony's own isn't included, as it may not be shared.

Sound eXchange needs Windows. With Wine it gets stuck on longer songs.
