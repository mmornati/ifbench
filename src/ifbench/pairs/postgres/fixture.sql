-- ifbench Postgres fixture: a small shop. Runs with search_path set to the target
-- schema, so every name below lands in that schema. Data is deterministic (no
-- random()), so check queries and expected values never drift.

CREATE TABLE customers (
    id          integer PRIMARY KEY,
    email       text NOT NULL UNIQUE,
    full_name   text NOT NULL,
    country     text NOT NULL,
    created_at  date NOT NULL,
    is_active   boolean NOT NULL DEFAULT true
);
COMMENT ON TABLE customers IS 'People who created an account. Inactive accounts cannot order.';

CREATE TABLE products (
    id            integer PRIMARY KEY,
    sku           text NOT NULL UNIQUE,
    name          text NOT NULL,
    category      text NOT NULL,
    price         numeric(10, 2) NOT NULL CHECK (price > 0),
    stock         integer NOT NULL DEFAULT 0,
    discontinued  boolean NOT NULL DEFAULT false
);

CREATE TABLE orders (
    id                integer PRIMARY KEY,
    customer_id       integer NOT NULL REFERENCES customers (id),
    status            text NOT NULL
        CONSTRAINT orders_status_check
        CHECK (status IN ('pending', 'paid', 'shipped', 'cancelled', 'refunded')),
    ordered_at        timestamptz NOT NULL,
    shipping_country  text NOT NULL
);
COMMENT ON TABLE orders IS 'Customer orders. Revenue counts only paid and shipped orders.';
CREATE INDEX orders_customer_idx ON orders (customer_id);

CREATE TABLE order_items (
    order_id    integer NOT NULL REFERENCES orders (id) ON DELETE CASCADE,
    product_id  integer NOT NULL REFERENCES products (id),
    quantity    integer NOT NULL CHECK (quantity > 0),
    unit_price  numeric(10, 2) NOT NULL,
    PRIMARY KEY (order_id, product_id)
);

CREATE TABLE reviews (
    id           integer PRIMARY KEY,
    product_id   integer NOT NULL REFERENCES products (id),
    customer_id  integer NOT NULL REFERENCES customers (id),
    rating       smallint NOT NULL CHECK (rating BETWEEN 1 AND 5),
    body         text NOT NULL DEFAULT '',
    created_at   date NOT NULL
);

-- Orders migrated from the previous shop system; not linked to customers.
CREATE TABLE orders_archive (
    legacy_id       text PRIMARY KEY,
    customer_email  text NOT NULL,
    total           numeric(10, 2) NOT NULL,
    archived_at     date NOT NULL
);

-- Deterministic pseudo-random numbers (Knuth multiplicative hash); dropped at the end.
CREATE FUNCTION ifb_h(i integer, salt integer, n integer) RETURNS integer
LANGUAGE sql IMMUTABLE AS
$$ SELECT ((((i::bigint * 7919 + salt) * 2654435761) % 4294967296) / 65536 % n)::integer $$;

INSERT INTO customers
SELECT i,
       format('customer%s@example.com', lpad(i::text, 3, '0')),
       (ARRAY['Alice','Bruno','Chiara','Dmitri','Elena','Farid','Giulia','Hiro','Ines','Jonas',
              'Kenji','Lucia'])[1 + ifb_h(i, 1, 12)]
         || ' ' ||
       (ARRAY['Martin','Rossi','Schmidt','Garcia','Smith','Tanaka','Dubois','Novak'])[1 + ifb_h(i, 2, 8)],
       (ARRAY['France','France','France','Italy','Italy','Germany','Germany','Spain',
              'United States','United States','Japan'])[1 + ifb_h(i, 3, 11)],
       date '2024-01-01' + ifb_h(i, 4, 700),
       ifb_h(i, 5, 8) <> 0
FROM generate_series(1, 80) AS i;

INSERT INTO products
SELECT i,
       format('SKU-%s', lpad(i::text, 4, '0')),
       (ARRAY['Notebook','Headphones','Desk Lamp','Puzzle','Phone Case','Cookbook',
              'Keyboard','Mug','Board Game','Charger','Backpack','Novel'])[1 + ifb_h(i, 6, 12)]
         || ' ' || (ARRAY['Mini','Pro','Classic','Max','Lite'])[1 + ifb_h(i, 7, 5)],
       (ARRAY['books','electronics','home','toys','accessories'])[1 + ifb_h(i, 8, 5)],
       (4 + ifb_h(i, 9, 180)) + 0.99,
       CASE WHEN ifb_h(i, 10, 6) = 0 THEN 0 ELSE ifb_h(i, 11, 60) + 1 END,
       ifb_h(i, 12, 9) = 0
FROM generate_series(1, 40) AS i;

INSERT INTO orders
SELECT i, c.id,
       (ARRAY['paid','paid','paid','shipped','shipped','shipped','shipped','pending','pending',
              'cancelled','refunded'])[1 + ifb_h(i, 13, 11)],
       timestamptz '2025-01-01 00:00:00+00'
         + make_interval(days => ifb_h(i, 14, 600), hours => ifb_h(i, 15, 24),
                         mins => ifb_h(i, 16, 60)),
       c.country
FROM generate_series(1, 400) AS i
JOIN LATERAL (
    SELECT id, country FROM customers
    WHERE is_active ORDER BY ifb_h(id + i * 131, 17, 100000), id LIMIT 1
) c ON true;

INSERT INTO order_items
SELECT DISTINCT ON (o.id, p.id) o.id, p.id, 1 + ifb_h(o.id * 10 + k, 19, 4), p.price
FROM orders o
CROSS JOIN LATERAL generate_series(1, 1 + ifb_h(o.id, 18, 4)) AS k
JOIN products p ON p.id = 1 + ifb_h(o.id * 10 + k, 20, 40)
ORDER BY o.id, p.id;

INSERT INTO reviews
SELECT i,
       1 + ifb_h(i, 21, 40),
       1 + ifb_h(i, 22, 80),
       (ARRAY[1,2,3,3,4,4,4,5,5,5])[1 + ifb_h(i, 23, 10)],
       CASE WHEN ifb_h(i, 24, 6) = 0 THEN '' ELSE format('Review %s: %s', i,
            (ARRAY['great','fine','broke after a week','as described','too small',
                   'would buy again'])[1 + ifb_h(i, 25, 6)]) END,
       date '2025-02-01' + ifb_h(i, 26, 500)
FROM generate_series(1, 150) AS i;

INSERT INTO orders_archive
SELECT format('L-%s', 1000 + i),
       format('legacy%s@example.org', i),
       (10 + ifb_h(i, 27, 400)) + 0.50,
       date '2023-01-01' + i * 9
FROM generate_series(1, 37) AS i;

DROP FUNCTION ifb_h(integer, integer, integer);

CREATE VIEW order_totals AS
SELECT o.id AS order_id, o.customer_id, o.status, sum(oi.quantity * oi.unit_price) AS total
FROM orders o JOIN order_items oi ON oi.order_id = o.id
GROUP BY o.id, o.customer_id, o.status;
