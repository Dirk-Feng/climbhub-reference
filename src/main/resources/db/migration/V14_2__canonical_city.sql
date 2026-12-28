-- V1 platform writes already stripped leading and trailing whitespace.
-- Keep the indexed lookup s.city = ? free of functions.
UPDATE shops SET city=RTRIM(LEFT(city,CHAR_LENGTH(city)-1))
WHERE CHAR_LENGTH(city)>2 AND RIGHT(city,1)='市';
