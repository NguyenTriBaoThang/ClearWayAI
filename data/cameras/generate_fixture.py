"""Generate the original ClearWayAI monochrome traffic replay, with no external inputs."""

from pathlib import Path


def replay_bytes() -> bytes:
    width, height = 64, 32
    clip = bytearray(b"YUV4MPEG2 W64 H32 F6:1 Ip A1:1 C420jpeg\n")
    for frame in range(12):
        luma = bytearray([45]) * (width * height)
        for x in range(0, width, 8):
            luma[16 * width + x : 16 * width + x + 4] = bytes([180]) * 4
        for y, x in ((8, 2 + frame * 4), (22, 52 - frame * 4)):
            for row in range(y, y + 4):
                start = row * width + x
                luma[start : start + 8] = bytes([220]) * 8
        clip.extend(b"FRAME\n" + luma + bytes([128]) * (width * height // 2))
    return bytes(clip)


if __name__ == "__main__":
    Path(__file__).with_name("traffic_replay.y4m").write_bytes(replay_bytes())
