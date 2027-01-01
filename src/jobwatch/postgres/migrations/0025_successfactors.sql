-- SuccessFactors careers sites, for sources the owner registers. Discovery tables are unchanged.
SET LOCAL search_path=jobwatch,pg_catalog;

ALTER TABLE sources DROP CONSTRAINT sources_provider_check;
ALTER TABLE sources ADD CONSTRAINT sources_provider_check
  CHECK (provider IN ('greenhouse','ashby','lever','workable','workday','smartrecruiters','successfactors'));
-- The board is the employer's own careers host. It is also the host that collection asks.
ALTER TABLE sources ADD CONSTRAINT sources_successfactors_board_check
  CHECK (provider<>'successfactors' OR (region='global' AND length(board)<=253
    AND board ~ '^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$'));
