from msie_kit.photos import from_prompt


def test_a_photo_from_its_prompt():
    prompt = {
        "identifier": "wc1",
        "segments": [
            {"key": "source_image", "asset": {"fileName": "abc.png"}},
            {"key": "face_box", "englishText": "0.1,0.2,0.3,0.4"},
        ]
        + [{"key": f"step_{n}", "englishText": f"edit {n}", "originalText": f"edit {n}"} for n in range(1, 6)],
    }
    photo = from_prompt(prompt)
    assert photo.source_url == "https://assets.rapidata.ai/abc.png"
    assert photo.face_box == (0.1, 0.2, 0.3, 0.4)
    assert photo.steps[4] == "edit 5"
