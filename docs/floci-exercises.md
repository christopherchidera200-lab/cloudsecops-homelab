# Floci manual exercises

Hands-on exercises for S3, DynamoDB and SQS against the local Floci emulator. Anything
that differs from real AWS goes in docs/floci-fidelity.md. Do not fix or retry a
surprise; record it.

## Setup

Use one terminal for the whole sheet.

```bash
cd /home/chris/projects/cloudsecops-homelab
make up
source scripts/lab-env.sh && bash scripts/check-isolation.sh || echo "STOP: isolation check failed"
run() { echo; echo "\$ $*"; "$@"; echo "[exit=$?]"; }
```

Run nothing below unless all seven isolation checks print OK.

## 1. S3

```bash
run aws s3 mb s3://lab-exercise-bucket
printf 'hello floci\n' > /tmp/hello.txt
run aws s3 cp /tmp/hello.txt s3://lab-exercise-bucket/docs/hello.txt
run aws s3 cp s3://lab-exercise-bucket/docs/hello.txt /tmp/hello-back.txt
sha256sum /tmp/hello.txt /tmp/hello-back.txt
md5sum /tmp/hello.txt
run aws s3api head-object --bucket lab-exercise-bucket --key docs/hello.txt
run aws s3api get-object --bucket lab-exercise-bucket --key docs/missing.txt /tmp/missing.txt
run aws s3 rb s3://lab-exercise-bucket
run aws s3 rm s3://lab-exercise-bucket/docs/hello.txt
run aws s3 rb s3://lab-exercise-bucket
```

Expected: the two hashes match; the ETag equals the MD5; the missing key fails with
NoSuchKey; the first rb fails with BucketNotEmpty; the last rb succeeds.

## 2. DynamoDB

```bash
run aws dynamodb create-table --table-name jobs \
  --attribute-definitions AttributeName=job_id,AttributeType=S AttributeName=status,AttributeType=S \
  --key-schema AttributeName=job_id,KeyType=HASH \
  --global-secondary-indexes 'IndexName=status-index,KeySchema=[{AttributeName=status,KeyType=HASH}],Projection={ProjectionType=ALL}' \
  --billing-mode PAY_PER_REQUEST
run aws dynamodb put-item --table-name jobs --item '{"job_id":{"S":"j1"},"status":{"S":"queued"},"version":{"N":"1"}}' --condition-expression 'attribute_not_exists(job_id)'
run aws dynamodb put-item --table-name jobs --item '{"job_id":{"S":"j1"},"status":{"S":"queued"},"version":{"N":"1"}}' --condition-expression 'attribute_not_exists(job_id)'
run aws dynamodb put-item --table-name jobs --item '{"job_id":{"S":"j2"},"status":{"S":"queued"},"version":{"N":"1"}}'
run aws dynamodb put-item --table-name jobs --item '{"job_id":{"S":"j3"},"status":{"S":"done"},"version":{"N":"1"}}'
run aws dynamodb query --table-name jobs --index-name status-index --key-condition-expression '#s = :q' --expression-attribute-names '{"#s":"status"}' --expression-attribute-values '{":q":{"S":"queued"}}' --query 'Items[].job_id.S'
run aws dynamodb update-item --table-name jobs --key '{"job_id":{"S":"j1"}}' --update-expression 'SET #s = :new, version = version + :one' --condition-expression 'version = :expected' --expression-attribute-names '{"#s":"status"}' --expression-attribute-values '{":new":{"S":"running"},":expected":{"N":"1"},":one":{"N":"1"}}'
run aws dynamodb update-item --table-name jobs --key '{"job_id":{"S":"j1"}}' --update-expression 'SET #s = :new, version = version + :one' --condition-expression 'version = :expected' --expression-attribute-names '{"#s":"status"}' --expression-attribute-values '{":new":{"S":"running"},":expected":{"N":"1"},":one":{"N":"1"}}'
run aws dynamodb get-item --table-name jobs --key '{"job_id":{"S":"j1"}}'
run aws dynamodb delete-table --table-name jobs --query 'TableDescription.TableStatus'
```

Expected: the second put fails with ConditionalCheckFailedException; the query returns
j1 and j2 only; the first update succeeds and the second fails; get-item shows status
running and version 2.

## 3. SQS and the dead-letter queue

```bash
run aws sqs create-queue --queue-name lab-dlq
DLQ_URL=$(aws sqs get-queue-url --queue-name lab-dlq --query QueueUrl --output text)
DLQ_ARN=$(aws sqs get-queue-attributes --queue-url "$DLQ_URL" --attribute-names QueueArn --query Attributes.QueueArn --output text)
cat > /tmp/lab-jobs-attrs.json <<EOF
{"VisibilityTimeout":"5","RedrivePolicy":"{\"deadLetterTargetArn\":\"$DLQ_ARN\",\"maxReceiveCount\":\"2\"}"}
EOF
run aws sqs create-queue --queue-name lab-jobs --attributes file:///tmp/lab-jobs-attrs.json
Q_URL=$(aws sqs get-queue-url --queue-name lab-jobs --query QueueUrl --output text)
run aws sqs send-message --queue-url "$Q_URL" --message-body '{"job_id":"j2"}'
Q='Messages[0].[Body,Attributes.ApproximateReceiveCount]'
aws sqs receive-message --queue-url "$Q_URL" --attribute-names All --query "$Q" --output text
aws sqs receive-message --queue-url "$Q_URL" --attribute-names All --query "$Q" --output text
sleep 6
aws sqs receive-message --queue-url "$Q_URL" --attribute-names All --query "$Q" --output text
sleep 6; aws sqs receive-message --queue-url "$Q_URL" --attribute-names All --query "$Q" --output text
sleep 6; aws sqs receive-message --queue-url "$Q_URL" --attribute-names All --query "$Q" --output text
aws sqs get-queue-attributes --queue-url "$DLQ_URL" --attribute-names ApproximateNumberOfMessages
aws sqs receive-message --queue-url "$DLQ_URL" --attribute-names All --query "$Q" --output text
run aws sqs delete-queue --queue-url "$Q_URL"
run aws sqs delete-queue --queue-url "$DLQ_URL"
rm -f /tmp/lab-jobs-attrs.json
```

Expected: the first receive returns the message with count 1; the immediate second
receive returns None (hidden); after 6 seconds it returns with count 2; later receives
on the main queue return None; the DLQ holds one message and a receive there returns
it.

## 4. Reset and cleanup

```bash
make reset
```

All emulator state is memory-only, so a reset returns Floci to empty. Create ad hoc
containers with docker run --rm, or remove them with docker rm -fv, so no unnamed
volumes are left behind.
