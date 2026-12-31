"""Validate Split-K arithmetic on one operator from an official ONNX model.

This script needs numpy, onnx, onnxruntime and Pillow. Garnet runs themselves
need only Python's standard library and the existing gem5 binary.
"""
import os
os.environ.setdefault('OMP_NUM_THREADS', '2')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '2')
os.environ.setdefault('MKL_NUM_THREADS', '2')

import argparse
import copy
import hashlib
import json
from pathlib import Path
import time


def peak_rss_mib():
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        class Counters(ctypes.Structure):
            _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in ('PeakWorkingSetSize', 'WorkingSetSize',
                    'QuotaPeakPagedPoolUsage', 'QuotaPagedPoolUsage', 'QuotaPeakNonPagedPoolUsage',
                    'QuotaNonPagedPoolUsage', 'PagefileUsage', 'PeakPagefileUsage')]
        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        ctypes.windll.kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        process = ctypes.windll.kernel32.GetCurrentProcess()
        get_memory = ctypes.windll.psapi.GetProcessMemoryInfo
        get_memory.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        get_memory.restype = wintypes.BOOL
        if get_memory(process, ctypes.byref(counters), counters.cb):
            return counters.PeakWorkingSetSize / 2**20
        return None
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 if os.uname().sysname != 'Darwin' else 2**20)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--model', type=Path, required=True)
    parser.add_argument('--image', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    import numpy as np
    import onnx
    from onnx import numpy_helper, helper
    import onnxruntime as ort
    started = time.perf_counter()
    model = onnx.shape_inference.infer_shapes(onnx.load(str(args.model)))
    shape_info = {x.name: x for x in (*model.graph.input, *model.graph.value_info, *model.graph.output)}
    def shape(name):
        if name not in shape_info:
            return None
        dims = shape_info[name].type.tensor_type.shape.dim
        return [int(x.dim_value) if x.dim_value else None for x in dims]
    weights = {x.name: x for x in model.graph.initializer}
    candidates = []
    for node in model.graph.node:
        if node.op_type != 'Conv' or len(node.input) < 2 or node.input[1] not in weights:
            continue
        dims = list(weights[node.input[1]].dims)
        a, b = shape(node.input[0]), shape(node.output[0])
        if dims == [256, 256, 3, 3] and a and b and a[1:] == b[1:] == [256, 14, 14]:
            candidates.append(node)
    if not candidates:
        raise SystemExit('No matching 256-channel 14x14 stride-one 3x3 Conv was found')
    node = candidates[0]
    attributes = {x.name: helper.get_attribute_value(x) for x in node.attribute}
    if attributes.get('strides', [1, 1]) != [1, 1] or attributes.get('group', 1) != 1:
        raise SystemExit('Only stride-one, group-one convolution is supported')
    taps = [node.input[0], node.output[0]]
    tapped_model = copy.deepcopy(model)
    del tapped_model.graph.output[:]
    for name in taps:
        tapped_model.graph.output.append(shape_info[name])
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(tapped_model.SerializeToString(), options,
                                 providers=['CPUExecutionProvider'])
    feed_name = session.get_inputs()[0].name
    if args.image:
        from PIL import Image
        image = Image.open(args.image).convert('RGB')
        w, h = image.size
        image = image.resize((round(w * 256 / min(w, h)), round(h * 256 / min(w, h))))
        w, h = image.size
        image = image.crop(((w - 224) // 2, (h - 224) // 2, (w + 224) // 2, (h + 224) // 2))
        values = np.asarray(image, dtype=np.float32) / 255.0
        values = (values - np.array([0.485, 0.456, 0.406], dtype=np.float32)) / np.array([0.229, 0.224, 0.225], dtype=np.float32)
        feed = values.transpose(2, 0, 1)[None].copy()
        input_kind = 'One RGB image with ImageNet normalization, used only for arithmetic checking'
    else:
        feed = np.random.default_rng(20261216).normal(size=(1, 3, 224, 224)).astype(np.float32)
        input_kind = 'Seeded synthetic input image, real model weights and graph'
    activation, reference = session.run(None, {feed_name: feed})
    if list(activation.shape) != [1, 256, 14, 14] or list(reference.shape) != [1, 256, 14, 14]:
        raise SystemExit('Unexpected runtime activation dimensions')
    kernel = numpy_helper.to_array(weights[node.input[1]])
    pads = attributes.get('pads', [1, 1, 1, 1])
    dilation = attributes.get('dilations', [1, 1])
    if dilation != [1, 1] or pads != [1, 1, 1, 1]:
        raise SystemExit('Expected dilation 1 and symmetric padding 1')
    padded = np.pad(activation, ((0, 0), (0, 0), (1, 1), (1, 1)))
    windows = np.lib.stride_tricks.sliding_window_view(padded, (3, 3), axis=(2, 3))
    matrix = windows.transpose(0, 2, 3, 1, 4, 5).reshape(196, 2304)
    kernel_matrix = kernel.reshape(256, 2304).T
    partials = [matrix[:, i * 576:(i + 1) * 576] @ kernel_matrix[i * 576:(i + 1) * 576]
                for i in range(4)]
    reduced = sum(partials).reshape(1, 14, 14, 256).transpose(0, 3, 1, 2)
    if len(node.input) > 2 and node.input[2]:
        reduced += numpy_helper.to_array(weights[node.input[2]])[None, :, None, None]
    max_error = float(np.max(np.abs(reduced - reference)))
    relative_max_error = max_error / max(1.0, float(np.max(np.abs(reference))))
    if relative_max_error > 5e-4:
        raise SystemExit(f'Split-K arithmetic mismatch, scaled maximum error {relative_max_error}')
    report = dict(status='Verified supplied ONNX graph, weights and Split-K numerical result',
                  model_file=args.model.name,
                  model_sha256=hashlib.sha256(args.model.read_bytes()).hexdigest(),
                  node=node.name, input_tensor=node.input[0], output_tensor=node.output[0],
                  input_shape=list(activation.shape), output_shape=list(reference.shape),
                  weight_shape=list(kernel.shape), gemm_MKN=[196, 2304, 256],
                  split_k_parts=4, k_per_chiplet=576, accumulator_bytes=4,
                  max_absolute_error=max_error, scaled_maximum_error=relative_max_error,
                  input_kind=input_kind, elapsed_seconds=time.perf_counter() - started,
                  peak_process_rss_mib=peak_rss_mib(), ort_intra_op_threads=2,
                  timing_note='Host inference time is not used as simulated chiplet timing.',
                  network_note='The network carries partial-sum sizes only. Numeric values are not transmitted by Garnet.',
                  source='https://github.com/onnx/models/tree/main/validated/vision/classification/resnet')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
