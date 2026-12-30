# SPDX-License-Identifier: GPL-2.0-only
"""Applies Pulse's changes to the kernel files copied by build.sh. Stops if a file is not as expected."""
import sys
from pathlib import Path

folder = Path(sys.argv[1])


def change(name, old, new):
    f = folder / name
    text = f.read_text()
    if text.count(old) != 1:
        sys.exit(f"{name}: expected exactly one place with:\n{old}\nfound {text.count(old)}")
    f.write_text(text.replace(old, new))


# The imaging bridge: accept the OV8858 under its Windows name.
change("ipu-bridge.c", "\t/* Omnivision OV8865 */\n",
       "\t/* Omnivision OV8858 */\n\tIPU_SENSOR_CONFIG(\"INT3477\", 1, 360000000),\n\t/* Omnivision OV8865 */\n")

# The sensor driver: find the sensor under that name, and run it at the 24 MHz its settings are made for.
change("ov8858.c", "static struct i2c_driver ov8858_i2c_driver = {\n",
       "static const struct acpi_device_id ov8858_acpi_match[] = {\n\t{ \"INT3477\" },\n\t{ }\n};\n"
       "MODULE_DEVICE_TABLE(acpi, ov8858_acpi_match);\n\nstatic struct i2c_driver ov8858_i2c_driver = {\n")
change("ov8858.c", "\t\t.of_match_table = ov8858_of_match,\n",
       "\t\t.of_match_table = ov8858_of_match,\n\t\t.acpi_match_table = ov8858_acpi_match,\n")
change("ov8858.c", "\tov8858->reset_gpio = devm_gpiod_get_optional(dev, \"reset\",\n",
       "\tret = clk_set_rate(ov8858->xvclk, OV8858_XVCLK_FREQ);\n\tif (ret)\n"
       "\t\treturn dev_err_probe(dev, ret, \"Failed to set xvclk rate\\n\");\n\n"
       "\tov8858->reset_gpio = devm_gpiod_get_optional(dev, \"reset\",\n")

# Wait for the imaging bridge, as the kernel's OV8865 driver does, instead of giving up.
change("ov8858.c", "\t\tdev_err(dev, \"Failed to get endpoint\\n\");\n\t\treturn -EINVAL;\n",
       "\t\treturn dev_err_probe(dev, -EPROBE_DEFER, \"Waiting for the imaging bridge\\n\");\n")

# The power chip: the CF-33's rails and pins (see README.md). VIO reuses the Surface Go entry: always on, 1.8 V.
change("tps68470_board_data.c", "static const struct dmi_system_id int3472_tps68470_board_data_table[] = {\n", """\
#define CF33_RAIL(_name, _uV, _supply)						\\
static struct regulator_consumer_supply cf33_##_name##_supplies[] = {		\\
	REGULATOR_SUPPLY(_supply, "i2c-INT3477:00"),				\\
};										\\
static const struct regulator_init_data cf33_##_name##_init_data = {		\\
	.constraints = {							\\
		.min_uV = _uV,							\\
		.max_uV = _uV,							\\
		.apply_uV = true,						\\
		.valid_ops_mask = REGULATOR_CHANGE_STATUS,			\\
	},									\\
	.num_consumer_supplies = ARRAY_SIZE(cf33_##_name##_supplies),		\\
	.consumer_supplies = cf33_##_name##_supplies,				\\
}

CF33_RAIL(core, 1200000, "dvdd");
CF33_RAIL(ana, 2815200, "avdd");
CF33_RAIL(vsio, 1800600, "dovdd");

/* On the HP Pro x2 612 G2 the same sensor module only answers while the lens rail is on. */
static const struct regulator_init_data cf33_vcm_init_data = {
	.constraints = {
		.min_uV = 2815200,
		.max_uV = 2815200,
		.apply_uV = true,
		.always_on = true,
	},
};

static const struct tps68470_regulator_platform_data cf33_tps68470_pdata = {
	.reg_init_data = {
		[TPS68470_CORE] = &cf33_core_init_data,
		[TPS68470_ANA]  = &cf33_ana_init_data,
		[TPS68470_VCM]  = &cf33_vcm_init_data,
		[TPS68470_VIO]  = &surface_go_tps68470_vio_reg_init_data,
		[TPS68470_VSIO] = &cf33_vsio_init_data,
	},
};

static struct gpiod_lookup_table cf33_int3477_gpios = {
	.dev_id = "i2c-INT3477:00",
	.table = {
		GPIO_LOOKUP("tps68470-gpio", 9, "reset", GPIO_ACTIVE_LOW),
		GPIO_LOOKUP("tps68470-gpio", 7, "powerdown", GPIO_ACTIVE_LOW),
		{ }
	}
};

static const struct int3472_tps68470_board_data cf33_tps68470_board_data = {
	.dev_name = "i2c-INT3472:05",
	.tps68470_regulator_pdata = &cf33_tps68470_pdata,
	.n_gpiod_lookups = 1,
	.tps68470_gpio_lookup_tables = {
		&cf33_int3477_gpios,
	},
};

static const struct dmi_system_id int3472_tps68470_board_data_table[] = {
	{
		.matches = {
			DMI_EXACT_MATCH(DMI_SYS_VENDOR, "Panasonic Corporation"),
			DMI_EXACT_MATCH(DMI_PRODUCT_NAME, "CF-33-1"),
		},
		.driver_data = (void *)&cf33_tps68470_board_data,
	},
""")
