-- 공공데이터포털 「금융위원회_주식시세정보」 원천 일봉(비수정) + 기준가.
-- 수정주가(daily_price)는 이 테이블에서 배치가 직접 계산한다:
--   기준가 = 종가 - 전일대비(vs).  조정계수 = 기준가 / 전일 원천 종가.
--   계수가 1이 아닌 날(분할·병합·유무상 증자 등) 이전 가격에 계수를 누적해 곱한다.
-- 기존 DB에는 수동으로 한 번 적용: mariadb kchart < sql/002_price_raw.sql

SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS daily_price_raw (
  ticker      CHAR(6)        NOT NULL,
  trade_date  DATE           NOT NULL,
  isin        CHAR(12)       NULL,
  name        VARCHAR(100)   NULL,
  open        DECIMAL(14,2)  NOT NULL,
  high        DECIMAL(14,2)  NOT NULL,
  low         DECIMAL(14,2)  NOT NULL,
  close       DECIMAL(14,2)  NOT NULL,
  change_amt  DECIMAL(14,2)  NOT NULL,   -- 전일 대비(vs)
  base_price  DECIMAL(14,2)  NOT NULL,   -- close - change_amt
  change_pct  DECIMAL(8,3)   NULL,       -- fltRt
  volume      BIGINT         NOT NULL,
  value       BIGINT         NULL,       -- 거래대금 trPrc
  list_shares BIGINT         NULL,       -- lstgStCnt
  marcap      BIGINT         NULL,       -- mrktTotAmt
  src         VARCHAR(10)    NOT NULL DEFAULT 'fsc',
  loaded_at   DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (ticker, trade_date),
  KEY ix_raw_date (trade_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
