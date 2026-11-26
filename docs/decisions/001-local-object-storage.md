# 001: Local object storage is RustFS, not MinIO

**Context.** PLAN.md section 2 locks "MinIO locally, S3-compatible bucket in the cloud". On 2026-11-16 neither `minio/minio` on Docker Hub nor `quay.io/minio/minio` can be pulled (Docker Hub: repository does not exist; Quay: 401). MinIO stopped publishing community images and the project is archived.

**Choice.** Use `rustfs/rustfs` (Apache 2.0, S3-compatible, pinned to 1.0.4) as the local object store in docker-compose and the kind overlay (W5D31). Buckets are created with `amazon/aws-cli` against the S3 API.

**Why.** The intent of the locked decision is "S3-compatible storage locally, swappable for a cloud bucket". All app code talks to it only through the S3 API (`S3_ENDPOINT`, `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`), so the server choice is invisible to the code. RustFS is the closest MinIO drop-in with a maintained image. Garage and SeaweedFS were viable but need more setup.
