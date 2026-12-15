# Widget protocol, version 2
1. A frame starts with the byte 0x7E and ends with the byte 0x7F.
2. The length field is two bytes, big-endian, and counts the payload only.
3. A receiver must drop a frame whose checksum does not match; it never replies to it.
4. The maximum payload is 1024 bytes. A longer frame is dropped.
5. Retries: a sender retries an unacknowledged frame at most 3 times, 200 ms apart.
