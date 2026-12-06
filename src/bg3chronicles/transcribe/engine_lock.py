"""The transcription engine's wheels (M2-17, ADR-013): written by
``scripts/gen_engine_lock.py`` from ``uv.lock``, do not edit.
"""

from bg3chronicles.transcribe.download import Pinned

PLATFORM = "cp312-win_amd64"
# changes whenever a wheel changes: the engine folder is engine/<VERSION>
VERSION = "59ef01866749"
# name, version, file, (url, size, sha256)
# fmt: off
WHEELS: tuple[tuple[str, str, str, Pinned], ...] = (
    ("av", "16.1.0", "av-16.1.0-cp312-cp312-win_amd64.whl", Pinned(
        "https://files.pythonhosted.org/packages/c8/b9/275df9607f7fb44317ccb1d4be74827185c0d410f52b6e2cd770fe209118/av-16.1.0-cp312-cp312-win_amd64.whl",
        31752045, "f49243b1d27c91cd8c66fdba90a674e344eb8eb917264f36117bf2b6879118fd",
    )),
    ("colorama", "0.4.6", "colorama-0.4.6-py2.py3-none-any.whl", Pinned(
        "https://files.pythonhosted.org/packages/d1/d6/3965ed04c63042e047cb6a3e6ed1a63a35087b6a609aa3a15ed8ac56c221/colorama-0.4.6-py2.py3-none-any.whl",
        25335, "4f1d9991f5acc0ca119f9d443620b77f9d6b33703e51011c16baf57afb285fc6",
    )),
    ("ctranslate2", "4.9.2", "ctranslate2-4.9.2-cp312-cp312-win_amd64.whl", Pinned(
        "https://files.pythonhosted.org/packages/03/e9/0d1f9fec50df4a8548663fd106a13a0220f95663d0bc811a4788e50145ed/ctranslate2-4.9.2-cp312-cp312-win_amd64.whl",
        23106467, "a934e7de1423696b7e880e946688829eecee9281e511cc183ee1301a9e23b969",
    )),
    ("faster-whisper", "1.2.1", "faster_whisper-1.2.1-py3-none-any.whl", Pinned(
        "https://files.pythonhosted.org/packages/05/99/49ee85903dee060d9f08297b4a342e5e0bcfca2f027a07b4ee0a38ab13f9/faster_whisper-1.2.1-py3-none-any.whl",
        1118909, "79a66ad50688c0b794dd501dc340a736992a6342f7f95e5811be60b5224a26a7",
    )),
    ("filelock", "4.3.2", "filelock-4.3.2-py3-none-any.whl", Pinned(
        "https://files.pythonhosted.org/packages/d7/4f/6429bb372197194e65bb33885cd112c7008c2b9cf7496285874aa274e506/filelock-4.3.2-py3-none-any.whl",
        244905, "02a8801bc6b2a80921bf3d7895c63084d53bae2a3c86783adce5ae2b89a1825b",
    )),
    ("flatbuffers", "25.12.19", "flatbuffers-25.12.19-py2.py3-none-any.whl", Pinned(
        "https://files.pythonhosted.org/packages/e8/2d/d2a548598be01649e2d46231d151a6c56d10b964d94043a335ae56ea2d92/flatbuffers-25.12.19-py2.py3-none-any.whl",
        26661, "7634f50c427838bb021c2d66a3d1168e9d199b0607e6329399f04846d42e20b4",
    )),
    ("fsspec", "2026.9.0", "fsspec-2026.9.0-py3-none-any.whl", Pinned(
        "https://files.pythonhosted.org/packages/6c/c0/a98505f18594f1bce828bb159cec0fcf9860562f1a2c85913409fc8f3d9e/fsspec-2026.9.0-py3-none-any.whl",
        221738, "8dd6e646e99ea382bd85f97a45e6b526a442d79423a7dc673f1e2756d05fcb5f",
    )),
    ("httpcore2", "2.18.0", "httpcore2-2.18.0-py3-none-any.whl", Pinned(
        "https://files.pythonhosted.org/packages/66/7c/20362d5cb203f5be2b182128967b5fb77dbeb159a5bcda4402468c9b24b0/httpcore2-2.18.0-py3-none-any.whl",
        87148, "6e41b9eb2ab5ec4a295cdb5aafe829bc927870fea18c08b68a59e38401727486",
    )),
    ("httpx2", "2.18.0", "httpx2-2.18.0-py3-none-any.whl", Pinned(
        "https://files.pythonhosted.org/packages/a8/a5/fe74fb4529649e553510ab82feb8108e2994935b52ff7e6afe7188d895ed/httpx2-2.18.0-py3-none-any.whl",
        99738, "38208e71fc37da11d103abdcfa47811d3c18eb0f4d1bcab87c7734fc8857e9bf",
    )),
    ("huggingface-hub", "2.6.0", "huggingface_hub-2.6.0-py3-none-any.whl", Pinned(
        "https://files.pythonhosted.org/packages/c1/ef/3987f7d9ac4af5b5c2b357af7b3a8c3fb5e54a06f41969faf2270737c992/huggingface_hub-2.6.0-py3-none-any.whl",
        867114, "d3b9bd106a477dc45cff89c2dff8877ea5bb6938c0b8427dba02a8a7f6fcbe79",
    )),
    ("numpy", "2.5.5", "numpy-2.5.5-cp312-cp312-win_amd64.whl", Pinned(
        "https://files.pythonhosted.org/packages/d1/71/b1ce51834c21020d189332979d38ba7350eb6cd7ca8c8ec424a663b0ca6f/numpy-2.5.5-cp312-cp312-win_amd64.whl",
        12580189, "919eb420662b0b4ba34889df503f3d5329775b0c1d5f7e5f5af4fba8315b1e30",
    )),
    ("onnxruntime", "1.32.0", "onnxruntime-1.32.0-cp312-cp312-win_amd64.whl", Pinned(
        "https://files.pythonhosted.org/packages/a9/3e/27039badc39a1b01628b6b40b1ff1bf4a886e6dfb2f311c483606b7c86f7/onnxruntime-1.32.0-cp312-cp312-win_amd64.whl",
        16698767, "efe7456952c243a05a53d5b8732953625144642c2f3989094277f6217f0c0c40",
    )),
    ("packaging", "26.4", "packaging-26.4-py3-none-any.whl", Pinned(
        "https://files.pythonhosted.org/packages/ba/7b/5504f91c9c2733f693d7759e50ede5d27119d4da7e5836c46d3b5ff81d56/packaging-26.4-py3-none-any.whl",
        140049, "81383611a09c1bc0b08b76e0fd5829d7c6824c65b27a6aee339da133f4233ea2",
    )),
    ("protobuf", "7.36.2", "protobuf-7.36.2-cp310-abi3-win_amd64.whl", Pinned(
        "https://files.pythonhosted.org/packages/8a/55/b77bda4e5e5f5971fb51b07663694690e9afdb9402136c16a522bd621cad/protobuf-7.36.2-cp310-abi3-win_amd64.whl",
        456514, "a300819d441e078a5608c0d3c709796bb548136058fda017ae51d425b44fd353",
    )),
    ("pyyaml", "6.0.4", "pyyaml-6.0.4-cp312-cp312-win_amd64.whl", Pinned(
        "https://files.pythonhosted.org/packages/a3/95/307a6ceafbad9a08300743d19329c31726224e583e05c4fe5358522ba283/pyyaml-6.0.4-cp312-cp312-win_amd64.whl",
        154452, "131d11bd9b60d705a6388366d77ed67850995a4d2be85fe149785a257c17e531",
    )),
    ("tokenizers", "0.23.3", "tokenizers-0.23.3-cp310-abi3-win_amd64.whl", Pinned(
        "https://files.pythonhosted.org/packages/d1/6c/24f074c9a0efb98e61b20aafe6b2641922d5db24e447d5d6daffd9e17555/tokenizers-0.23.3-cp310-abi3-win_amd64.whl",
        2872101, "1f0823bb00c5fdc98e487354d54dd55a03848d61a1a0bf29a68c77f24f3b26c3",
    )),
    ("tqdm", "4.70.1", "tqdm-4.70.1-py3-none-any.whl", Pinned(
        "https://files.pythonhosted.org/packages/a7/03/921a3d3c75785aca9ebfbfcabfbc3a1be12e2ab5265deb026d55a5a3f83e/tqdm-4.70.1-py3-none-any.whl",
        80199, "c293e525e6fef9c20e8728fd4612df02a0aa31bb5fe91ecd93e123b1b7bffa73",
    )),
    ("truststore", "0.10.5", "truststore-0.10.5-py3-none-any.whl", Pinned(
        "https://files.pythonhosted.org/packages/51/e9/3a7820be2bb0fe53b6bc9c3be26d3d1158004e4c3ab953aa6840b955b1e9/truststore-0.10.5-py3-none-any.whl",
        19017, "9aaaedaefaf06d8b206278cf8b5012bc897f485a874503501e12d776df78951c",
    )),
)
# fmt: on
# packages the engine needs that the app already has: packaging/build.py bundles them
# whole, so the engine finds every submodule
SHARED_MODULES = ("anyio", "click", "h11", "idna", "typing_extensions")
