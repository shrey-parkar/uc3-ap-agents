-- V006: mock stock system. Goods-received notes (GRNs) recorded by outlets when deliveries arrive.
-- Read-only to the agents.

CREATE TABLE stock.goods_received (
    grn_id             BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_goods_received PRIMARY KEY,
    grn_no             NVARCHAR(30)  NOT NULL CONSTRAINT UQ_grn_no UNIQUE,
    outlet_id          VARCHAR(20)   NOT NULL CONSTRAINT FK_grn_outlet REFERENCES accounting.outlets(outlet_id),
    creditor_id        VARCHAR(10)   NOT NULL CONSTRAINT FK_grn_creditor REFERENCES accounting.creditors(creditor_id),
    received_date      DATE          NOT NULL,
    delivery_note_no   NVARCHAR(60)  NULL,
    supplier_invoice_ref NVARCHAR(60) NULL,   -- sometimes written on the delivery note; often empty
    received_by        NVARCHAR(80)  NOT NULL,
    kind               VARCHAR(15)   NOT NULL CONSTRAINT DF_grn_kind DEFAULT 'delivery',
    status             VARCHAR(20)   NOT NULL CONSTRAINT DF_grn_status DEFAULT 'received',
    created_at         DATETIME2(3)  NOT NULL CONSTRAINT DF_grn_created DEFAULT SYSUTCDATETIME(),
    CONSTRAINT CK_grn_kind CHECK (kind IN ('delivery', 'service_done', 'return')),
    CONSTRAINT CK_grn_status CHECK (status IN ('received', 'partially_received', 'cancelled'))
);
GO
CREATE INDEX IX_grn_creditor_date ON stock.goods_received(creditor_id, received_date);
GO

CREATE TABLE stock.goods_received_lines (
    grn_line_id        BIGINT IDENTITY(1,1) NOT NULL CONSTRAINT PK_grn_lines PRIMARY KEY,
    grn_id             BIGINT        NOT NULL CONSTRAINT FK_grn_lines_grn REFERENCES stock.goods_received(grn_id),
    line_no            INT           NOT NULL,
    item_description   NVARCHAR(300) NOT NULL,
    quantity           DECIMAL(18,3) NOT NULL,   -- negative for returns
    unit               NVARCHAR(20)  NULL,
    agreed_unit_price  DECIMAL(18,4) NULL,       -- price agreed with the supplier, excl. VAT
    CONSTRAINT UQ_grn_lines UNIQUE (grn_id, line_no)
);
GO
