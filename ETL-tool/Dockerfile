# Lambda container image — the same package the CLI and tests run.
#
# 3.12 rather than 3.11 on purpose: the 3.11 image is Amazon Linux 2, whose
# glibc 2.26 predates the manylinux_2_28 wheels that current numpy, pandas and
# pyarrow ship. On that base pip falls back to building numpy from source and
# the build fails for want of a compiler toolchain. The 3.12 image is AL2023
# (glibc 2.34), so every dependency installs as a wheel.
FROM public.ecr.aws/lambda/python:3.12

COPY requirements.txt ${LAMBDA_TASK_ROOT}/
RUN pip install --no-cache-dir -r ${LAMBDA_TASK_ROOT}/requirements.txt

COPY etl/ ${LAMBDA_TASK_ROOT}/etl/
COPY handler.py ${LAMBDA_TASK_ROOT}/

CMD ["handler.lambda_handler"]
