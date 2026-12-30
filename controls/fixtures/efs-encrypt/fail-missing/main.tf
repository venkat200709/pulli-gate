resource "aws_efs_file_system" "shared" {
  throughput_mode = "bursting"
}
