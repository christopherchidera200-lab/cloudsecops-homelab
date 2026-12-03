# infra/local

Terraform root for the lab's data layer. It creates an S3 bucket, a DynamoDB table
with a status index, and an SQS queue with a dead-letter queue, in the Floci
emulator only. It has no variables, and every endpoint is hard-coded in providers.tf.

## Use (in a lab shell)

```bash
source scripts/lab-env.sh
cd infra/local
terraform init -input=false
terraform plan -out=tfplan
terraform apply tfplan
```

## After make reset

make reset wipes Floci's memory, but Terraform's state file still lists the old
resources. Delete the stale state first, then apply again:

```bash
cd infra/local
rm -f terraform.tfstate terraform.tfstate.backup tfplan
terraform plan -out=tfplan
terraform apply tfplan
```

State files are gitignored and disposable.
