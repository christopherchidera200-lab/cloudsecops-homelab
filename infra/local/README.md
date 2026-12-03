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
resources. This is safe: the next plan notices that every resource "has been deleted"
outside Terraform and proposes to create them again. No state clean-up is needed.

```bash
cd infra/local
terraform plan -out=tfplan
terraform apply tfplan
```

Expect about a minute: each SQS queue takes roughly 25 seconds to create in Floci.
Delete terraform.tfstate and terraform.tfstate.backup only if you want a completely
fresh start. State files are gitignored and disposable.
