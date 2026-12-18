-- 공공데이터포털 「금융위원회_지수시세정보」 일봉(코스피 지수). 첫 화면 지수 차트에 쓴다.
-- 기존 DB에는 수동으로 한 번 적용: mariadb kchart < sql/003_market_index.sql

SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS market_index_daily (
  index_name  VARCHAR(20)    NOT NULL,   -- KOSPI
  trade_date  DATE           NOT NULL,
  open        DECIMAL(12,2)  NULL,
  high        DECIMAL(12,2)  NULL,
  low         DECIMAL(12,2)  NULL,
  close       DECIMAL(12,2)  NOT NULL,
  change_amt  DECIMAL(12,2)  NULL,       -- 전일 대비(vs)
  change_pct  DECIMAL(8,3)   NULL,       -- 등락률(fltRt)
  volume      BIGINT         NULL,       -- 거래량(trqu)
  value       BIGINT         NULL,       -- 거래대금(trPrc)
  src         VARCHAR(10)    NOT NULL DEFAULT 'fsc',
  loaded_at   DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (index_name, trade_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
