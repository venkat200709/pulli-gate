resource "aws_instance" "web" {
  ami           = "ami-00000000000000000"
  instance_type = "t3.micro"

  root_block_device {
    encrypted = true
  }
}
