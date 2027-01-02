"""反例夹具：执行期主动抛异常，验证宿主失败隔离。"""


def compute(inputs: dict, params: dict | None = None) -> dict:
    raise RuntimeError("bad_runtime_factor 执行期抛异常")
