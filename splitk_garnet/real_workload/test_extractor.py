"""Optional ONNX integration test using an artificial graph and random weights.

This verifies the extractor implementation, not a pretrained ResNet model.
"""
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import importlib.util
spec = importlib.util.spec_from_file_location('splitk_fixture', HERE.parent / 'selftest.py')
fixtures = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixtures)


def main():
    import numpy as np
    import onnx
    from onnx import TensorProto, helper, numpy_helper
    generator = np.random.default_rng(20261216)
    first = generator.normal(0, 0.05, (256, 3, 1, 1)).astype(np.float32)
    second = generator.normal(0, 0.02, (256, 256, 3, 3)).astype(np.float32)
    bias = generator.normal(0, 0.01, 256).astype(np.float32)
    graph = helper.make_graph([
        helper.make_node('AveragePool', ['input'], ['pooled'], kernel_shape=[16, 16], strides=[16, 16]),
        helper.make_node('Conv', ['pooled', 'w1'], ['activation'], kernel_shape=[1, 1]),
        helper.make_node('Conv', ['activation', 'w2', 'bias'], ['output'], name='artificial_3x3_fixture',
                         kernel_shape=[3, 3], strides=[1, 1], pads=[1, 1, 1, 1]),
    ], 'artificial_test_only',
        [helper.make_tensor_value_info('input', TensorProto.FLOAT, [1, 3, 224, 224])],
        [helper.make_tensor_value_info('output', TensorProto.FLOAT, [1, 256, 14, 14])],
        [numpy_helper.from_array(first, 'w1'), numpy_helper.from_array(second, 'w2'),
         numpy_helper.from_array(bias, 'bias')])
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid('', 13)])
    model.ir_version = 9
    with fixtures.synthetic_directory() as out:
        path = out / 'artificial_fixture.onnx'
        onnx.save(model, str(path))
        output = out / 'report.json'
        environment = dict(os.environ)
        environment['PYTHONPATH'] = os.pathsep.join(sys.path)
        result = subprocess.run([sys.executable, str(HERE / 'extract_validate.py'),
                                 '--model', str(path), '--output', str(output)],
                                env=environment, capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(result.stdout + '\n' + result.stderr)
        report = json.loads(output.read_text(encoding='utf-8'))
        assert report['scaled_maximum_error'] < 5e-4
        assert report['input_shape'] == report['output_shape'] == [1, 256, 14, 14]
        saved = dict(status='PASS on artificial ONNX fixture. Pretrained ResNet has not been validated.',
                     scaled_maximum_error=report['scaled_maximum_error'],
                     peak_process_rss_mib=report['peak_process_rss_mib'],
                     elapsed_seconds=report['elapsed_seconds'])
        (HERE / 'extractor_test_result.json').write_text(json.dumps(saved, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(saved, indent=2))


if __name__ == '__main__':
    main()
