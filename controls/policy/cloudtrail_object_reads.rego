package pulli.rules.cloudtrail_object_reads

import data.pulli.cloudtrail

applies := cloudtrail.trails

otherwise := "does not record who reads objects in every bucket"

holds contains trail.address if {
	some trail in applies
	cloudtrail.records_objects(trail, "ReadOnly")
}
