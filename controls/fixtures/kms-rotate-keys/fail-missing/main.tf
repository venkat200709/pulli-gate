resource "aws_kms_key" "logs" {
  description = "Encrypts the logs"
}
