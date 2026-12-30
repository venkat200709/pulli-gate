package pulli.rules.cloudtrail_all_regions

import data.pulli.cloudtrail

applies := cloudtrail.trails

otherwise := "does not record every management event in every region"

holds contains trail.address if {
	some trail in applies
	trail.values.is_multi_region_trail == true
	object.get(trail.values, "enable_logging", true) == true
	every side in object.keys(cloudtrail.sides) {
		cloudtrail.manages(trail, side)
	}
}
