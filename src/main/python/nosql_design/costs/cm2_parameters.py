# Fixed CM2 parameters for the Azure Cosmos DB experiments.

cosmosdb = {
    "p_RU": 0.00000025,     # 0.25 · 10^−7 $/RU
    "p_DR": 30000,          # KB/RU
    "p_IR": 300000,         # B/RU
    "p_DW": 60,             # B/RU
    "p_S": 0.25             # $/GB
}

pm = {
    "bool": 1,
    "str": 1,
    "date": 19,
    "int": 8,
    "float": 8,
    "docOverhead": 1250,
    "min_qr": 3 * cosmosdb["p_RU"],                     # $^{QR} = min $ per query read = 7.5 · 10^−7 $
    "min_qw": 6 * cosmosdb["p_RU"],                     # $^{QW} = min $ per query write = 1.5 · 10^−6 $
    "usd_ix": cosmosdb["p_RU"]/cosmosdb["p_IR"],        # $^{IR} = $ per B of index read = 8.33 · 10^−17 $
    "usd_doc_r": cosmosdb["p_RU"]/cosmosdb["p_DR"],     # $^{DR} = $ per B of doc read = 8.33 · 10^−12 $
    "usd_doc_w": cosmosdb["p_RU"]/cosmosdb["p_DW"],     # $^{DW} = $ per B of doc write = 4.55 · 10^−9 $
    "usd_s": 0.00000000025,                             # $^{S} = $ per B of storage = 2.5 · 10^−10 $   
}
