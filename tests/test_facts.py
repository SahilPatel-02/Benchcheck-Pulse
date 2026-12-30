"""Facts on the dashboard tiles: the screen's own data, the Wi-Fi card and the sound chip."""
import struct

from backend.probes import edid, facts, sysinfo


def timing(w, h, hz, hb=160, vb=60, mm=(345, 215)):
    clock = round((w + hb) * (h + vb) * hz / 10_000)
    return struct.pack("<H", clock) + bytes([w & 255, hb & 255, w >> 8 << 4 | hb >> 8, h & 255, vb & 255, h >> 8 << 4 | vb >> 8, 48, 32, 0, 0,
                                             mm[0] & 255, mm[1] & 255, mm[0] >> 8 << 4 | mm[1] >> 8, 0, 0, 0])


def text(tag, words):
    return bytes([0, 0, 0, tag, 0]) + (words + "\n").encode().ljust(13)[:13]


def screen(*extra):
    """A 16 inch BOE laptop screen, 2560x1600 at 60 Hz in the first block."""
    b = bytearray(b"\0\xff\xff\xff\xff\xff\xff\0" + struct.pack(">H", 2 << 10 | 15 << 5 | 5) + bytes(6) + bytes([10, 33, 1, 4, 0xB5, 34, 22]) + bytes(31))
    b += timing(2560, 1600, 60) + text(0xFE, "BOE CQ") + text(0xFE, "NE160QDM-NZ1") + text(0x10, "")
    b += bytes([len(extra)])
    b += bytes([-sum(b) % 256])
    return bytes(b) + b"".join(extra)


def displayid(w, h, hz, hb=160, vb=60):
    clock = round((w + hb) * (h + vb) * hz / 10_000) - 1
    t = clock.to_bytes(3, "little") + b"\0" + struct.pack("<8H", w - 1, hb - 1, 0, 0, h - 1, vb - 1, 0, 0)
    return (b"\x70\x13" + bytes([23, 0, 0]) + bytes([3, 0, 20]) + t).ljust(128, b"\0")


def test_screen_describes_itself():
    d = edid.parse(screen())
    assert (d["maker"], d["model"], d["inches"], d["hz"], d["bits"], d["made"]) == ("BOE", "NE160QDM-NZ1", 16.0, 60, 10, 2023)


def test_high_refresh_rate_comes_from_the_extra_block():
    assert edid.parse(screen(displayid(2560, 1600, 165)))["hz"] == 165


def test_damaged_screen_data_gives_nothing():
    bad = bytearray(screen())
    bad[60] ^= 1
    assert edid.parse(bytes(bad)) == {} and edid.parse(b"") == {}


def test_built_in_screen_comes_first(sysroot):
    root = sysroot({"/sys/class/drm/card0-DP-1/status": "connected", "/sys/class/drm/card0-DP-1/modes": "1920x1080",
                    "/sys/class/drm/card0-eDP-1/status": "connected", "/sys/class/drm/card0-eDP-1/modes": "2560x1600"})
    (root / "sys/class/drm/card0-eDP-1/edid").write_bytes(screen())
    d = sysinfo.displays()
    assert [x["connector"] for x in d] == ["eDP-1", "DP-1"] and d[0]["inches"] == 16.0


def test_wifi_generation_and_card():
    log = "[ 5.1] iwlwifi 0000:00:14.3: Detected Intel(R) Wi-Fi 6E AX211 160MHz, REV=0x430"
    assert facts.parse_wifi("VHT Capabilities\n HE Iftypes: managed\n * 5955 MHz [1]", log) == {"gen": "Wi-Fi 6E", "card": "Intel AX211"}
    assert facts.parse_wifi("HT20/HT40\nVHT Capabilities\n * 5180.0 MHz", "")["gen"] == "Wi-Fi 5"


def test_sound_chip_is_not_the_hdmi_one(sysroot):
    sysroot({"/proc/asound/card0/codec#2": "Codec: Intel Raptorlake HDMI\n", "/proc/asound/card1/codec#0": "Codec: Realtek ALC287\nAddress: 0\n"})
    assert facts.sound() == "Realtek ALC287"


def test_cores_and_threads(sysroot):
    sysroot({"/proc/cpuinfo": "\n\n".join(f"processor : {i}\nmodel name : X\nphysical id : 0\ncore id : {i // 2}" for i in range(4))})
    assert sysinfo.cpu() == {"model": "X", "threads": 4, "cores": 2}


def test_panel_type_comes_from_the_model_number_or_not_at_all():
    known = {"LP140WF6-SPD4": "IPS", "M140NWF5 R3": "IPS", "B156HAN02.1": "IPS", "NE160QDM-NZ1": "IPS", "N161HCA-EA3": "IPS",
             "B140HTN02.0": "TN", "LP156WH3-TLS1": "TN", "N156HGA-EA3": "TN", "NT156FHM-N41": "TN", "ATNA60CL10-0": "OLED",
             "VVX12T041N00": "", "LQ156M1JW01": "", "MNE007QS3-6": "", "DELL": "", "": ""}
    assert {k: edid.panel_type(k) for k in known} == known
    assert edid.panel_type("7VHVV B156HAN02.1") == "IPS" and edid.parse(screen())["type"] == "IPS"
