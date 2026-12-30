package pulli.rules.ec2_encrypt_volumes

import data.pulli.stack

applies := stack.of_any({"aws_instance", "aws_ebs_volume"})

otherwise := "has a volume that is not encrypted"

by_default if {
	some item in stack.of("aws_ebs_encryption_by_default")
	item.values.enabled == true
}

holds contains item.address if {
	some item in applies
	by_default
}

holds contains volume.address if {
	some volume in stack.of("aws_ebs_volume")
	volume.values.encrypted == true
}

holds contains server.address if {
	some server in stack.of("aws_instance")
	count(stack.parts(server, "root_block_device")) == 1
	every volume in array.concat(stack.parts(server, "root_block_device"), stack.parts(server, "ebs_block_device")) {
		volume.encrypted == true
	}
}
