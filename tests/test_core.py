import numpy as np
from app.rag import nearest, split

def test_split_covers_text():
    parts = split("a" * 3000)
    assert all(len(p) <= 1200 for p in parts) and sum(map(len, parts)) >= 3000
    assert split("") == []

def test_nearest_orders_by_similarity():
    rows = [{"n": i, "embedding": np.array(v, dtype=np.float32).tobytes()}
            for i, v in enumerate([[0, 1], [1, 0]])]
    assert nearest(np.array([1, 0], dtype=np.float32), rows, 1)[0]["n"] == 1
