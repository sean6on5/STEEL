# What finds the face and the background in portrait photos

Everything runs in the browser, on this computer. Nothing is downloaded and photos aren't sent anywhere.

| File | What it is | From | License |
|---|---|---|---|
| `modnet.onnx` | MODNet portrait matting, 16-bit | [ZHKKKe/MODNet](https://github.com/ZHKKKe/MODNet), as converted in Xenova/modnet | Apache 2.0 |
| `face_landmarker.task` | MediaPipe Face Landmarker model | storage.googleapis.com/mediapipe-models | Apache 2.0 |
| `vision_bundle.mjs`, `vision_wasm_internal.*` | @mediapipe/tasks-vision 1.5.0 | npm | Apache 2.0 |
| `ort.wasm.min.js`, `ort-wasm-simd-threaded.*` | onnxruntime-web 1.31.1, © Microsoft Corporation | npm | MIT |

`worker.js` is the editor's own.
