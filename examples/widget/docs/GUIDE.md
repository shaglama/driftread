# Getting started with widgets
Every frame begins with 0x7E and ends with 0x7F, so a reader can find frame edges.
The length field is two bytes in big-endian order; it counts only the payload.
If a checksum fails, the receiver replies with a NAK so the sender can resend at once.
Payloads can be up to 1024 bytes long.
A sender retries an unanswered frame up to 3 times, waiting 200 ms between tries.
