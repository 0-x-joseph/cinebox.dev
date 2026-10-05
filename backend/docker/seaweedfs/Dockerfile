# Wraps the upstream image so s3.json is baked in rather than mounted.
#
# This is deliberate. SeaweedFS opens the S3 gateway with `defaultEffect: Allow`
# when it cannot read a config file, so a runtime bind-mount that is missing or
# mistyped would leave every avatar and personal export world-readable. Baking it
# in makes "no config" impossible, and keeps the credentials under version
# control alongside the compose service that uses them.
FROM chrislusf/seaweedfs:4.47

COPY s3.json /etc/seaweedfs/s3.json