"""Minimal OpenCV surface used by the video probe."""

from typing import Any

CAP_PROP_FRAME_WIDTH: int
CAP_PROP_FRAME_HEIGHT: int
CAP_PROP_FPS: int
CAP_PROP_FRAME_COUNT: int
CAP_PROP_POS_FRAMES: int
FONT_HERSHEY_SIMPLEX: int
LINE_AA: int


class VideoCapture:
    def __init__(self, filename: str) -> None: ...
    def isOpened(self) -> bool: ...  # noqa: N802
    def get(self, property_id: int) -> float: ...
    def set(self, property_id: int, value: float) -> bool: ...
    def read(self) -> tuple[bool, Any]: ...
    def release(self) -> None: ...


class VideoWriter:
    def __init__(
        self,
        filename: str,
        fourcc: int,
        fps: float,
        frame_size: tuple[int, int],
    ) -> None: ...
    def isOpened(self) -> bool: ...  # noqa: N802
    def write(self, frame: Any) -> None: ...
    def release(self) -> None: ...


def VideoWriter_fourcc(*codes: str) -> int: ...  # noqa: N802
def rectangle(
    image: Any,
    point1: tuple[int, int],
    point2: tuple[int, int],
    color: tuple[int, int, int],
    thickness: int,
) -> Any: ...
def line(
    img: Any,
    pt1: tuple[int, int],
    pt2: tuple[int, int],
    color: tuple[int, int, int],
    thickness: int = ...,
) -> Any: ...
def getTextSize(
    text: str,
    font_face: int,
    font_scale: float,
    thickness: int,
) -> tuple[tuple[int, int], int]: ...
def putText(
    image: Any,
    text: str,
    origin: tuple[int, int],
    font_face: int,
    font_scale: float,
    color: tuple[int, int, int],
    thickness: int,
    line_type: int,
) -> Any: ...
def fillPoly(image: Any, points: list[Any], color: tuple[int, int, int]) -> Any: ...
def addWeighted(
    source1: Any,
    alpha: float,
    source2: Any,
    beta: float,
    gamma: float,
    destination: Any,
) -> Any: ...
def arrowedLine(
    image: Any,
    point1: tuple[int, int],
    point2: tuple[int, int],
    color: tuple[int, int, int],
    thickness: int,
    line_type: int,
    *,
    tipLength: float,
) -> Any: ...
def polylines(
    image: Any,
    points: list[Any],
    closed: bool,
    color: tuple[int, int, int],
    thickness: int,
    line_type: int,
) -> Any: ...
def imwrite(filename: str, image: Any) -> bool: ...
def imread(filename: str) -> Any: ...
