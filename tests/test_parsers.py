from backend.probes import radios, sysinfo

DMIDECODE = """# dmidecode 3.5
Handle 0x0010, DMI type 17, 92 bytes
Memory Device
\tSize: 8 GB
\tLocator: ChannelA-DIMM0
\tType: DDR4
\tSpeed: 2667 MT/s
\tManufacturer: Samsung
\tPart Number: M471A1K43DB1-CTD

Handle 0x0011, DMI type 17, 92 bytes
Memory Device
\tSize: No Module Installed
\tLocator: ChannelB-DIMM0
"""

IW = """BSS aa:bb:cc:dd:ee:01(on wlp2s0)
\tsignal: -71.00 dBm
\tSSID: Shop-Guest
BSS aa:bb:cc:dd:ee:02(on wlp2s0)
\tsignal: -48.00 dBm
\tSSID:
"""


def test_dmidecode_memory_skips_empty_slots():
    mods = sysinfo.parse_dmidecode_memory(DMIDECODE)
    assert len(mods) == 1
    assert mods[0]["size"] == "8 GB" and mods[0]["slot"] == "ChannelA-DIMM0" and mods[0]["type"] == "DDR4"


def test_iw_scan_sorted_by_signal_and_hidden_ssid():
    nets = radios.parse_iw_scan(IW)
    assert nets[0] == {"ssid": "(hidden)", "signal": -48.0}
    assert nets[1]["ssid"] == "Shop-Guest"


def test_nmea_fix_and_satellites():
    fix, sats = radios._nmea_summary([
        "$GPGSV,3,1,11,03,03,111,00*74",
        "$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47",
    ])
    assert fix is True and sats == 11
    assert radios._nmea_summary(["$GPGGA,,,,,,0,00,,,M,,M,,*66"]) == (False, 0)


def test_installed_memory_is_the_sum_of_the_modules():
    from backend.probes.sysinfo import module_gb
    assert module_gb("8 GB") == 8 and module_gb("8192 MB") == 8 and module_gb("No Module Installed") == 0


def test_graphics_name_without_codes():
    from backend.probes.sysinfo import clean_gpu
    assert clean_gpu("Intel Corporation UHD Graphics [8086:9bc4] (rev 05)") == "Intel UHD Graphics"
