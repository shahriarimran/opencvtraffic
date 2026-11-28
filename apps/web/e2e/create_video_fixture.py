"""Create the deterministic local MP4 used by the browser workflow test."""

from pathlib import Path

import cv2
import numpy as np


def main() -> None:
    fixture = Path(__file__).parent / "fixtures" / "tiny.mp4"
    if fixture.exists():
        existing = cv2.VideoCapture(str(fixture))
        readable, _ = existing.read()
        existing.release()
        if readable:
            return
    fixture.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(
        str(fixture),
        cv2.VideoWriter_fourcc(*"mp4v"),
        5.0,
        (96, 64),
    )
    if not writer.isOpened():
        raise RuntimeError("The OpenCV MP4 writer is unavailable.")
    for index in range(5):
        frame = np.zeros((64, 96, 3), dtype=np.uint8)
        frame[:, :, 1] = 40 + index * 30
        cv2.putText(
            frame,
            f"F{index}",
            (28, 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (255, 255, 255),
            2,
        )
        writer.write(frame)
    writer.release()
    capture = cv2.VideoCapture(str(fixture))
    readable, _ = capture.read()
    capture.release()
    if not readable:
        raise RuntimeError("The generated MP4 could not be read back.")


if __name__ == "__main__":
    main()
