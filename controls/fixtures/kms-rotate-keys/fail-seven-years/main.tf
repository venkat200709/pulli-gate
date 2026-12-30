resource "aws_kms_key" "files" {
  description             = "Encrypts files"
  enable_key_rotation     = true
  rotation_period_in_days = 2560
}
