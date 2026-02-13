let
    Bronze_Source = Lakehouse.Contents(null){[workspaceId = WorkspaceId]}[Data]{[lakehouseId = LakehouseId]}[Data],
    Bronze_Files = Bronze_Source{[Id = "bronze/retail_transactions"]}[Data],
    FilterDates = Table.SelectRows(Bronze_Files, each Text.StartsWith([Name], "date=")),
    ExpandFolders = Table.ExpandTableColumn(FilterDates, "Content", {"Name", "Content"}),
    ParseJSON = Table.TransformColumns(ExpandFolders, {{"Content", Json.Document}}),
    ExpandTransaction = Table.ExpandRecordColumn(ParseJSON, "Content",
        {"EventId", "InvoiceNumber", "TransactionType", "TransactionStatus",
         "TransactionDatetime", "Store", "Customer", "TransactionTotals",
         "Currency", "Channel", "Metadata"}),
    ExpandStore = Table.ExpandRecordColumn(ExpandTransaction, "Store",
        {"StoreNumber", "StoreName", "StoreType"}),
    ExpandCustomer = Table.ExpandRecordColumn(ExpandStore, "Customer",
        {"CustomerId", "CustomerType"}),
    ExpandCurrency = Table.ExpandRecordColumn(ExpandCustomer, "Currency",
        {"TransactionCurrency", "BaseCurrency", "ExchangeRate"}),
    ExpandTotals = Table.ExpandRecordColumn(ExpandCurrency, "TransactionTotals",
        {"GrossAmount", "TotalDiscount", "NetBeforeTax", "TaxAmount", "FinalPayable"}),
    RenameColumns = Table.RenameColumns(ExpandTotals, {
        {"EventId", "event_id"}, {"InvoiceNumber", "invoice_no"},
        {"TransactionType", "transaction_type"}, {"TransactionStatus", "transaction_status"},
        {"TransactionDatetime", "transaction_datetime"},
        {"StoreNumber", "store_no"}, {"StoreName", "store_name"}, {"StoreType", "store_type"},
        {"CustomerId", "customer_id"}, {"CustomerType", "customer_type"},
        {"TransactionCurrency", "transaction_currency"}, {"BaseCurrency", "base_currency"},
        {"ExchangeRate", "exchange_rate"},
        {"GrossAmount", "gross_amount"}, {"TotalDiscount", "total_discount"},
        {"NetBeforeTax", "net_before_tax"}, {"TaxAmount", "tax_amount"},
        {"FinalPayable", "final_payable"}
    }),
    AddIngestionTs = Table.AddColumn(RenameColumns, "ingestion_timestamp",
        each DateTimeZone.UtcNow(), type datetimezone),
    AddBatchId = Table.AddColumn(AddIngestionTs, "batch_id",
        each "BATCH-001", type text),
    AddRecordHash = Table.AddColumn(AddBatchId, "record_hash",
        each Text.Combine({[invoice_no], [store_no], Text.From([transaction_datetime])}, "|"), type text),
    AddValidation = Table.AddColumn(AddRecordHash, "is_valid_record", each
        [invoice_no] <> null and [invoice_no] <> "" and
        [transaction_status] <> null and
        List.Contains({"COMPLETED", "PENDING", "CANCELLED", "REFUNDED"}, [transaction_status]) and
        [store_no] <> null and
        [exchange_rate] <> null, type logical),
    ChangeTypes = Table.TransformColumnTypes(AddValidation, {
        {"transaction_datetime", type datetime},
        {"exchange_rate", type number},
        {"gross_amount", Currency.Type},
        {"total_discount", Currency.Type},
        {"net_before_tax", Currency.Type},
        {"tax_amount", Currency.Type},
        {"final_payable", Currency.Type}
    })
in
    ChangeTypes
