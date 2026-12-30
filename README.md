# Pulli's gate

Checks the Terraform in a pull request against the CIS AWS Foundations Benchmark, comments with the result, and blocks the merge while a check is open.

In Tamil, a *pulli* is a dot. A kolam is a line drawn around dots, and it is only finished when the line closes. Here every check is a dot, and the line closes when all of them hold.

This repository holds the checking part of Pulli, and a sample stack in [`stacks/shop`](stacks/shop) that the gate protects. [How to use it in your own repository](docs/gate.md).

[The rest of Pulli](https://github.com/venkat200709/pulli) writes Terraform from a request in plain English, and repairs what is open. A script makes this copy, so changes start there. [Apache License 2.0](LICENSE).

By N. Venkatesan and Neethivendhan.T.
