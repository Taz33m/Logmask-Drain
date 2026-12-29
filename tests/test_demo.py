from demo.build import data


def test_demo_tracks_real_parser_results():
    cases = data()
    swap = cases["protected"]["replacement"]
    assert (swap["new"], swap["removed"], swap["affected"], swap["first"]) == (1, 1, 4, 9)
    assert cases["default"]["replacement"]["new"] == 0
    assert cases["protected"]["noise"]["new"] == 0
    assert cases["protected"]["spike"]["new"] == 0
    assert sum(r[0].endswith("404") for r in cases["protected"]["spike"]["rows"]) == 20
