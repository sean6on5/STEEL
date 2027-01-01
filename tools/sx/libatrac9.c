/* Stands in for Sony's libatrac9.dll, which sx.exe won't start without. Every function fails, so sx.exe can't make
   ATRAC9 files. The songs of NHL Legacy are EALayer3, which doesn't need it.

   Built with: x86_64-w64-mingw32-gcc -shared -nostdlib -Os -s -e DllMain -o libatrac9.dll libatrac9.c */

#define FAILS(name) __declspec(dllexport) int name(void) { return -1; }

FAILS(sceAt9EncEncode)
FAILS(sceAt9EncFlush)
FAILS(sceAt9EncInit)
FAILS(sceAt9EncSetEncParam)
FAILS(sceAt9GetCodecInfo)
FAILS(sceAt9ReleaseHandle)
__declspec(dllexport) void *sceAt9GetHandle(void) { return 0; }

int __stdcall DllMain(void *module, unsigned reason, void *reserved) { return 1; }
