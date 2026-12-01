CREATE OR REPLACE VIEW `retail-data-pipeline-516009.retail_mart.v_sales_report` AS
SELECT
  DATE(f.invoice_ts) AS sales_date,
  DATE_TRUNC(DATE(f.invoice_ts), MONTH) AS sales_month,
  f.country,
  f.stock_code,
  COALESCE(p.description, f.description) AS product_description,
  COALESCE(p.is_product, FALSE) AS is_product,
  f.invoice_no,
  f.is_cancelled,
  f.quantity,
  f.line_amount,
  IF(NOT f.is_cancelled AND f.line_amount > 0, f.line_amount, 0) AS gross_sales,
  IF(f.is_cancelled, ABS(f.line_amount), 0) AS returns_value,
  IF(NOT f.is_cancelled AND f.line_amount > 0, f.line_amount, 0)
    - IF(f.is_cancelled, ABS(f.line_amount), 0) AS net_sales,
  IF(NOT f.is_cancelled AND f.quantity > 0, f.quantity, 0) AS units_sold
FROM `retail-data-pipeline-516009.retail_mart.fact_sales` f
LEFT JOIN `retail-data-pipeline-516009.retail_mart.dim_product` p
  USING (stock_code);