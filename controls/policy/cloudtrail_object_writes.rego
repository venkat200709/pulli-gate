package pulli.rules.cloudtrail_object_writes

import data.pulli.cloudtrail

applies := cloudtrail.trails

otherwise := "does not record who changes objects in every bucket of every region"

holds contains trail.address if {
	some trail in applies
	cloudtrail.everywhere(trail)
	cloudtrail.records_objects(trail, "WriteOnly")
}
