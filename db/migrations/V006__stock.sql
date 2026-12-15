-- V006: mock stock system. Table 13 of 20. One row per item received; the GRN header
-- (number, outlet, supplier, date) repeats on each line. Read-only to the agents.

CREATE TABLE stock.goods_received_lines (
    grn_line_id           BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_grn_lines PRIMARY KEY,
    grn_number            NVARCHAR(30)  NOT NULL,
    line_no               INT           NOT NULL,
    outlet_id             VARCHAR(20)   NOT NULL CONSTRAINT FK_grn_outlet REFERENCES core.outlets(outlet_id),
    supplier_id           VARCHAR(10)   NOT NULL CONSTRAINT FK_grn_supplier REFERENCES accounting.suppliers(supplier_id),
    received_date         DATE          NOT NULL,
    kind                  VARCHAR(15)   NOT NULL CONSTRAINT DF_grn_kind DEFAULT 'delivery',
    delivery_note_no      NVARCHAR(60)  NULL,
    supplier_invoice_ref  NVARCHAR(60)  NULL,   -- sometimes written on the delivery note; often empty
    received_by           NVARCHAR(80)  NOT NULL,
    item_description      NVARCHAR(300) NOT NULL,
    quantity              DECIMAL(18,3) NOT NULL,   -- negative for returns
    unit                  NVARCHAR(20)  NULL,
    agreed_unit_price     DECIMAL(18,4) NULL,       -- price agreed with the supplier, excl. VAT
    net_amount            AS (CAST(quantity * agreed_unit_price AS DECIMAL(18,2))) PERSISTED,
    created_at            DATETIME2(3)  NOT NULL CONSTRAINT DF_grn_created DEFAULT SYSUTCDATETIME(),
    CONSTRAINT UQ_grn_lines UNIQUE (grn_number, line_no),
    CONSTRAINT CK_grn_kind CHECK (kind IN ('delivery', 'service_done', 'return')),
    CONSTRAINT CK_grn_return_sign CHECK ((kind = 'return' AND quantity < 0) OR (kind <> 'return' AND quantity > 0))
);
GO
CREATE INDEX IX_grn_supplier_date ON stock.goods_received_lines(supplier_id, received_date);
GO
