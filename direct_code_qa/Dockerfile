FROM node:22-alpine@sha256:286344ef340c151df65af44a8c8cf2996c1783073d49b88fabcf90a56ea82023
RUN apk add --no-cache python3 openssl
WORKDIR /opt/qa
COPY *.py *.mjs ./
RUN python3 -m py_compile *.py && node --check index.mjs && node --check direct-consumer.mjs
CMD ["sh","-c","set -e; python3 provision_test.py; python3 n8n_lifecycle_test.py; python3 credential_lifecycle_test.py; python3 direct_delivery_test.py; node check.mjs; echo DIRECT_CODE_RESULT=PASS"]
