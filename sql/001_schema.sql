-- kchart 스키마 v0.1
-- 분류 정의서 v0.1의 daily_regime / daily_tag / pattern_track 초안을 그대로 따르고,
-- 수집·해설·배치 감사용 테이블을 더했다.
-- 최초 기동 시 MariaDB 컨테이너가 MARIADB_DATABASE 안에서 실행한다.

SET NAMES utf8mb4;

-- ---------------------------------------------------------------
-- 1. 종목 마스터
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS stock_master (
  ticker          CHAR(6)      NOT NULL,
  name            VARCHAR(100) NOT NULL,
  market          VARCHAR(10)  NOT NULL DEFAULT 'KOSPI',
  sec_type        ENUM('COMMON','PREFERRED','SPAC','REIT','INFRA','OTHER') NOT NULL DEFAULT 'COMMON',
  first_trade_date DATE        NULL,          -- 수집된 첫 거래일(상장일 근사)
  last_seen_date  DATE         NULL,          -- 종목 목록에서 마지막으로 확인된 날
  is_active       TINYINT(1)   NOT NULL DEFAULT 1,   -- 상장폐지 시 0
  exclude_reason  VARCHAR(50)  NULL,
  marcap          BIGINT       NULL,          -- 시가총액(목록 기준일)          -- 구조적 제외 사유(우선주·스팩·리츠 등). 일 단위 제외는 v_universe에서
  created_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (ticker),
  KEY ix_master_type (sec_type, is_active)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------
-- 2. 일봉 (수정주가). 국면 스레드 kospi_regime/db.py 의 daily_price 와 같은 이름·컬럼
--    수정 이벤트(분할·증자 등)가 생기면 해당 종목 전체 이력을 다시 받아 덮어쓴다.
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS daily_price (
  ticker      CHAR(6)        NOT NULL,
  trade_date  DATE           NOT NULL,
  open        DECIMAL(14,2)  NOT NULL,
  high        DECIMAL(14,2)  NOT NULL,
  low         DECIMAL(14,2)  NOT NULL,
  close       DECIMAL(14,2)  NOT NULL,
  volume      BIGINT         NOT NULL,
  value       BIGINT         NULL,           -- 거래대금(원). 네이버 소스는 종가×거래량 근사
  change_pct  DECIMAL(8,3)   NULL,           -- 거래소 등락률(기준가 대비)
  is_halted   TINYINT(1)     NOT NULL DEFAULT 0,
  src         VARCHAR(10)    NOT NULL DEFAULT 'naver',  -- naver | pykrx
  loaded_at   DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (ticker, trade_date),
  KEY ix_ohlcv_date (trade_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 수정주가 재적재 로그: 일일 수집에서 기준가 불일치로 감지한 종목
CREATE TABLE IF NOT EXISTS adjust_event (
  ticker        CHAR(6)       NOT NULL,
  detected_date DATE          NOT NULL,
  prev_close_db DECIMAL(14,2) NULL,          -- DB에 있던 전일 종가
  prev_close_krx DECIMAL(14,2) NULL,         -- 오늘 등락률로 역산한 전일 기준가
  ratio         DECIMAL(12,6) NULL,
  reloaded_at   DATETIME      NULL,
  PRIMARY KEY (ticker, detected_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------
-- 3. 1단 추세 국면 (정의서 v0.1 + halted, kospi_regime/db.py 와 동일 컬럼)
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS daily_regime (
  trade_date    DATE        NOT NULL,
  ticker        CHAR(6)     NOT NULL,
  regime        ENUM('UP_STRONG','UP_TURN','RANGE','DOWN_TURN','DOWN_STRONG','NA') NOT NULL,
  regime_since  DATE        NULL,            -- 현재 국면 확정일
  candidate     VARCHAR(16) NULL,            -- 전환 후보(확인 대기 중)
  ma20 DECIMAL(14,2), ma60 DECIMAL(14,2), ma120 DECIMAL(14,2),
  atr14 DECIMAL(14,4), adx14 DECIMAL(6,2), slope60 DECIMAL(8,3), vol_ratio DECIMAL(8,2),
  halted        TINYINT(1)  NOT NULL DEFAULT 0,  -- 거래정지일(직전 판정 유지)
  rule_ver      VARCHAR(10) NOT NULL,
  PRIMARY KEY (trade_date, ticker),
  KEY ix_regime_ticker (ticker, trade_date),
  KEY ix_regime_date (trade_date, regime)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------
-- 4. 2단 이벤트 태그
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS daily_tag (
  trade_date DATE        NOT NULL,
  ticker     CHAR(6)     NOT NULL,
  tag        VARCHAR(20) NOT NULL,   -- SURGE, PLUNGE, VOL_SPIKE, HIGH_52W, LOW_52W, BOX_BREAK, PULLBACK, REBOUND
  evidence   JSON        NULL,       -- 판정에 쓴 값
  rule_ver   VARCHAR(10) NOT NULL,
  PRIMARY KEY (trade_date, ticker, tag),
  KEY ix_tag_ticker (ticker, trade_date),
  KEY ix_tag_date (tag, trade_date),
  CHECK (evidence IS NULL OR JSON_VALID(evidence))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------
-- 5. 3단 패턴 추적 (패턴·해설 스레드 chartlab/db.py 와 동일하게 맞춤)
--    정의서 v0.1 + detected_date(형성 중으로 처음 잡힌 날) + UNIQUE(ticker, pattern, start_date, rule_ver)
--    매일 전체 이력을 재계산해 upsert 하므로 같은 패턴은 한 행으로 덮어쓴다.
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS pattern_track (
  pattern_id    BIGINT AUTO_INCREMENT PRIMARY KEY,
  ticker        CHAR(6) NOT NULL,
  pattern       ENUM('DOUBLE_BOTTOM','DOUBLE_TOP','HEAD_SHOULDERS','TRIANGLE') NOT NULL,
  status        ENUM('FORMING','CONFIRMED','INVALID') NOT NULL,
  start_date    DATE NOT NULL,
  end_date      DATE NOT NULL,
  detected_date DATE NOT NULL,
  status_date   DATE NOT NULL,
  points        JSON NOT NULL,         -- 저점·고점·넥라인 좌표, 삼각수렴 유형·돌파 방향 등
  rule_ver      VARCHAR(10) NOT NULL,
  updated_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uk_pattern (ticker, pattern, start_date, rule_ver),
  KEY ix_status (ticker, status),
  KEY ix_status_date (status_date, status),
  CHECK (JSON_VALID(points))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------
-- 6. LLM 해설 (chartlab/db.py 와 동일)
--    국면이 바뀐 날 또는 패턴이 완성된 날만 생성. 종목·날짜당 1건.
--    input_hash 가 같으면 재실행 때 LLM을 다시 부르지 않는다.
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS daily_commentary (
  trade_date    DATE NOT NULL,
  ticker        CHAR(6) NOT NULL,
  title         VARCHAR(80) NOT NULL,
  body          TEXT NOT NULL,
  source        ENUM('llm','template','template_quota','template_error') NOT NULL,
  model         VARCHAR(64) NULL,
  attempts      TINYINT NOT NULL,
  input_hash    CHAR(16) NOT NULL,
  input_json    JSON NOT NULL,         -- LLM에 넣은 근거값(숫자 대조 기준)
  verify_errors JSON NULL,
  created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (trade_date, ticker),
  KEY ix_hash (input_hash),
  CHECK (JSON_VALID(input_json))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------
-- 7. 배치 감사 로그 (단계별 건수, 재실행 추적)
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS batch_run (
  run_id      BIGINT AUTO_INCREMENT PRIMARY KEY,
  dag_id      VARCHAR(100) NOT NULL,
  task_id     VARCHAR(100) NOT NULL,
  trade_date  DATE         NULL,
  status      ENUM('OK','SKIP','FAIL') NOT NULL,
  row_count   INT          NULL,
  note        VARCHAR(500) NULL,
  started_at  DATETIME     NOT NULL,
  finished_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY ix_run_date (trade_date, dag_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------
-- 8. 판정 대상 유니버스 (일 단위)
--    구조적 제외(stock_master.exclude_reason) + 상장 120거래일 미만 + 당일 거래정지 제외
-- ---------------------------------------------------------------
CREATE OR REPLACE VIEW v_universe AS
SELECT o.trade_date,
       o.ticker,
       m.name,
       m.first_trade_date,
       o.is_halted
FROM daily_price o
JOIN stock_master m ON m.ticker = o.ticker
WHERE m.exclude_reason IS NULL
  AND m.sec_type = 'COMMON';
-- 상장 120거래일 미만은 뷰에서 거르지 않는다: 분류 모듈이 'NA'(데이터 부족)로 기록해야 하므로
-- 거래일 수는 분류 모듈이 종목별 시계열 길이로 센다(상관 서브쿼리는 200만 행에서 느림).
