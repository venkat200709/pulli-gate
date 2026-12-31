package pulli.rules.cloudtrail_all_regions

import data.pulli.cloudtrail

applies := cloudtrail.trails

otherwise := "does not record every management event in every region"

holds contains trail.address if {
	some trail in applies
	cloudtrail.everywhere(trail)
	every side in object.keys(cloudtrail.sides) {
		cloudtrail.manages(trail, side)
	}
}
