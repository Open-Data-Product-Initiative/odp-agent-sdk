# Provisional technical review

Reviewer: technical review by the benchmark implementer; not independently approved by a domain expert. Weather field interpretations must be confirmed with the data owner.

Expected meanings are in `reference.json`. `correct` means the available label and vocabulary context are consistent with that meaning; `uncertain` means the evidence or specificity is insufficient. The weather subset was chosen after earlier exploratory runs and is not representative. The set of acceptable URIs is not exhaustive. Candidates found after an incomplete search are excluded from selected precision.

Evidence source and retrieval time are recorded in `results/review-evidence.json`.

## Weather

User-supplied weather-station JSON snapshot; meanings inferred from field names and not confirmed by station documentation.

### `/*/wind_speed`

Expected: Speed of the wind at the station; unspecified averaging period and unit.

- no-llm: notEvaluated; search complete.
- llm: [https://lod.nal.usda.gov/nalt/4651](https://lod.nal.usda.gov/nalt/4651); search complete; judgment correct.
- Vocabulary evidence: prefLabel: wind speed; broader: wind.

### `/*/wind_dir`

Expected: Direction of the wind at the station; reference convention and unit unspecified.

- no-llm: notEvaluated; search complete.
- llm: [http://aims.fao.org/aos/agrovoc/c_29583](http://aims.fao.org/aos/agrovoc/c_29583); search complete; judgment correct.
- Vocabulary evidence: prefLabel: wind direction; definition: The direction from which the wind is blowing; broader: properties.

### `/*/solar_rad`

Expected: Solar radiation measured at the station; unit unspecified.

- no-llm: notEvaluated; search complete.
- llm: [http://aims.fao.org/aos/agrovoc/c_14415](http://aims.fao.org/aos/agrovoc/c_14415); search complete; judgment correct.
- Vocabulary evidence: prefLabel: solar radiation; definition: Amount of power received from the sun per unit area over a specified period of time. Although the International System (SI) unit for solar radiation is the watt per square meter per second (W/m2/s), it is commonly expressed in kilowatt per square meter per year (kW/m2/year) or in megajoules per square meter per day (MJ/m2/day).; broader: electromagnetic radiation.

### `/*/dew_point`

Expected: Dew-point temperature at the station; unit unspecified.

- no-llm: [http://aims.fao.org/aos/agrovoc/c_f3609849](http://aims.fao.org/aos/agrovoc/c_f3609849); search complete; judgment correct.
- llm: [http://aims.fao.org/aos/agrovoc/c_f3609849](http://aims.fao.org/aos/agrovoc/c_f3609849); search complete; judgment correct.
- Vocabulary evidence: prefLabel: dew point; definition: The temperature corresponding to saturation (100 percent relative humidity) for a given absolute humidity at constant pressure.; definition: http://aims.fao.org/aos/agrovoc/xDef_cc5f5545; definition: http://aims.fao.org/aos/agrovoc/xDef_c300106f; definition: http://aims.fao.org/aos/agrovoc/xDef_145b7086; definition: http://aims.fao.org/aos/agrovoc/xDef_a060fe3d; broader: transition temperatures.

### `/*/wind_chill`

Expected: Wind-chill temperature or index at the station; exact convention unspecified.

- no-llm: unresolved; search complete.
- llm: unresolved; search complete.

### `/*/heat_index`

Expected: Heat index at the station; exact convention unspecified.

- no-llm: unresolved; search complete.
- llm: unresolved; search complete.


## Agriculture

Synthetic crop-field record; these definitions specify the intended meanings.

### `/crop`

Expected: Crop species grown in the field, such as wheat.

- no-llm: notEvaluated; search complete.
- llm: [http://www.yso.fi/onto/afo/p1432](http://www.yso.fi/onto/afo/p1432); search complete; judgment uncertain.
- Vocabulary evidence: prefLabel: crop; broader: animate physical whole.

### `/field_area`

Expected: Area of the cultivated field.

- no-llm: [http://aims.fao.org/aos/agrovoc/c_77edfe55](http://aims.fao.org/aos/agrovoc/c_77edfe55); search complete; judgment correct.
- llm: [http://aims.fao.org/aos/agrovoc/c_77edfe55](http://aims.fao.org/aos/agrovoc/c_77edfe55); search complete; judgment correct.
- Vocabulary evidence: prefLabel: field area; definition: An area quality inherent in a field.; broader: area.

### `/soil_moisture`

Expected: Moisture content of soil in the field.

- no-llm: notEvaluated; search complete.
- llm: [https://lod.nal.usda.gov/nalt/21959](https://lod.nal.usda.gov/nalt/21959); search complete; judgment correct.
- Vocabulary evidence: prefLabel: soil water content; broader: soil hydraulic properties.

### `/soil_temperature`

Expected: Temperature of soil in the field.

- no-llm: notEvaluated; search complete.
- llm: [http://aims.fao.org/aos/agrovoc/c_7197](http://aims.fao.org/aos/agrovoc/c_7197); search complete; judgment correct.
- Vocabulary evidence: prefLabel: soil temperature; broader: temperature; broader: soil chemicophysical properties.

### `/irrigation_volume`

Expected: Volume of irrigation water applied to the field.

- no-llm: unresolved; search complete.
- llm: unresolved; search complete.

### `/harvest_date`

Expected: Calendar date when the crop was harvested.

- no-llm: [https://lod.nal.usda.gov/nalt/44664](https://lod.nal.usda.gov/nalt/44664); search complete; judgment correct.
- llm: [https://lod.nal.usda.gov/nalt/44664](https://lod.nal.usda.gov/nalt/44664); search complete; judgment correct.
- Vocabulary evidence: prefLabel: harvest date; broader: harvesting.


## Energy

Synthetic electricity-meter record; these definitions specify the intended meanings.

### `/electricity_consumption`

Expected: Electric energy consumed by the site.

- no-llm: [http://www.yso.fi/onto/yso/p15953](http://www.yso.fi/onto/yso/p15953); search complete; judgment correct.
- llm: [http://www.yso.fi/onto/yso/p15953](http://www.yso.fi/onto/yso/p15953); search complete; judgment correct.
- Vocabulary evidence: prefLabel: electricity consumption; broader: energy consumption (energy technology); broader: energy consumption.

### `/electricity_generation`

Expected: Electric energy generated by the site.

- no-llm: [https://lod.nal.usda.gov/nalt/302199](https://lod.nal.usda.gov/nalt/302199); search complete; judgment correct.
- llm: [https://lod.nal.usda.gov/nalt/302199](https://lod.nal.usda.gov/nalt/302199); search complete; judgment correct.
- Vocabulary evidence: prefLabel: electricity generation; broader: energy conversion.

### `/power`

Expected: Instantaneous electrical power.

- no-llm: notEvaluated; search complete.
- llm: [http://www.yso.fi/onto/yso/p10712](http://www.yso.fi/onto/yso/p10712); search complete; judgment uncertain.
- Vocabulary evidence: prefLabel: power (physics); prefLabel: power; broader: derived quantities.

### `/voltage`

Expected: Electrical potential difference.

- no-llm: [http://www.yso.fi/onto/yso/p15755](http://www.yso.fi/onto/yso/p15755); search complete; judgment correct.
- llm: [http://www.yso.fi/onto/yso/p15755](http://www.yso.fi/onto/yso/p15755); search complete; judgment correct.
- Vocabulary evidence: prefLabel: voltage; prefLabel: voltage (derived quantities); broader: derived quantities.

### `/current`

Expected: Electrical current.

- no-llm: notEvaluated; search complete.
- llm: [https://lod.nal.usda.gov/nalt/36152](https://lod.nal.usda.gov/nalt/36152); search complete; judgment correct.
- Vocabulary evidence: prefLabel: electric current; broader: electricity.

### `/measurement_time`

Expected: Time at which the electrical readings were measured.

- no-llm: unresolved; search complete.
- llm: unresolved; search complete.


## Transport

Synthetic vehicle telemetry record; these definitions specify the intended meanings.

### `/vehicle_speed`

Expected: Speed at which the vehicle travels.

- no-llm: unresolved; search complete.
- llm: [http://aims.fao.org/aos/agrovoc/c_24248](http://aims.fao.org/aos/agrovoc/c_24248); search complete; judgment uncertain.
- Vocabulary evidence: prefLabel: speed; definition: The speed of an object is the magnitude of the change of its position; it is thus a scalar quantity. Speed has the dimensions of distance divided by time.; broader: mechanical properties; broader: measure.

### `/distance_travelled`

Expected: Distance travelled by the vehicle.

- no-llm: unresolved; search complete.
- llm: unresolved; search complete.

### `/latitude`

Expected: Geographical latitude of the vehicle position.

- no-llm: notEvaluated; search complete.
- llm: [http://www.yso.fi/onto/gtk/GTK2015ID2008](http://www.yso.fi/onto/gtk/GTK2015ID2008); search complete; judgment uncertain.
- Vocabulary evidence: prefLabel: latitude.

### `/longitude`

Expected: Geographical longitude of the vehicle position.

- no-llm: notEvaluated; search complete.
- llm: [https://lod.nal.usda.gov/nalt/37448](https://lod.nal.usda.gov/nalt/37448); search complete; judgment correct.
- Vocabulary evidence: prefLabel: longitude; broader: environmental factors; broader: geographical coordinates.

### `/fuel_consumption`

Expected: Fuel consumption by the vehicle.

- no-llm: [http://www.yso.fi/onto/afo/p5573](http://www.yso.fi/onto/afo/p5573); search complete; judgment correct.
- llm: [http://www.yso.fi/onto/afo/p5573](http://www.yso.fi/onto/afo/p5573); search complete; judgment correct.
- Vocabulary evidence: prefLabel: fuel consumption; broader: consumption.

### `/vehicle_type`

Expected: Category of vehicle, such as a bus.

- no-llm: unresolved; search complete.
- llm: [http://www.yso.fi/onto/yso/p25980](http://www.yso.fi/onto/yso/p25980); search partial; judgment uncertain.
- Vocabulary evidence: prefLabel: vehicle classes; broader: classes; broader: http://www.yso.fi/onto/yso/p25710.
