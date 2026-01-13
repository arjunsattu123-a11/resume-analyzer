from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from logger import logger

class DB:
    def __init__(self, host, user, password, port, service, cache_arr_varchar=False):
        try:
            DIALECT = 'oracle'
            DRIVER = 'cx_oracle'
            connection_url = f"{DIALECT}+{DRIVER}://{user}:{password}@{host}:{port}/?service_name={service}"

            self.engine = create_engine(
                connection_url,
                pool_size=10,
                max_overflow=20,
                pool_timeout=30,
                pool_pre_ping=True,
            )

            logger.info(f"DB Engine created successfully for service `{service}` at {host}:{port}")

            # --- Cache type object ---
            self.arr_varchar_type = None
            if cache_arr_varchar:
                with self.engine.connect() as conn:
                    raw_conn = conn.connection
                    self.arr_varchar_type = raw_conn.gettype("ARR_VARCHAR")
                    logger.info(f"Cached ARR_VARCHAR type successfully for `{service}`")

        except Exception as e:
            logger.exception(f"Failed to initialize DB engine: {e}")
            raise

    def execute_query(self, query, params=None):
        try:
            with self.engine.connect() as conn:
                result = conn.execute(text(query), params or {}).fetchone()
                logger.info(f"DB query result: {result}")
                return result
        except SQLAlchemyError as e:
            logger.exception(f"DB query execution failed: {e}")
            return None

    def call_pro_vas_get_bucketbalance(self, msisdn, network_id):
        conn = None
        cursor = None
        try:
            conn = self.engine.raw_connection()
            cursor = conn.cursor()
            driver = self.engine.dialect.dbapi

            # --- Reuse cached type ---
            arr_type = self.arr_varchar_type

            po_bucket_name = arr_type.newobject()
            po_bucket_applicable_array = arr_type.newobject()
            po_bucket_value_array = arr_type.newobject()
            po_expiry_date = arr_type.newobject()
            po_array_count = cursor.var(driver.NUMBER)
            po_error_code = cursor.var(driver.NUMBER)

            cursor.callproc(
                "pro_vas_get_bucketbalance",
                [
                    msisdn,
                    network_id,
                    po_bucket_name,
                    po_bucket_applicable_array,
                    po_bucket_value_array,
                    po_expiry_date,
                    po_array_count,
                    po_error_code,
                ],
            )

            bucket_names = po_bucket_name.aslist()
            bucket_applicable = po_bucket_applicable_array.aslist()
            bucket_values = po_bucket_value_array.aslist()
            expiry_dates = po_expiry_date.aslist()
            array_count_val = po_array_count.getvalue()
            error_code_val = po_error_code.getvalue()

            # logger.info(f"Bucket names: {bucket_names}")
            # logger.info(f"Bucket types: {bucket_applicable}")
            # logger.info(f"Bucket values: {bucket_values}")
            # logger.info(f"Expiry dates: {expiry_dates}")
            # logger.info(f"Array count: {array_count_val}")
            # logger.info(f"err code: {error_code_val}")

            return {
                "bucket_names": bucket_names,
                "bucket_applicable": bucket_applicable,
                "bucket_values": bucket_values,
                "expiry_dates": expiry_dates,
                "array_count": int(array_count_val or 0),
                "error_code": int(error_code_val) if error_code_val is not None else -1,
            }

        except Exception as e:
            logger.exception(f"Failed to execute pro_vas_get_bucketbalance: {e}")
            return None

        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()
