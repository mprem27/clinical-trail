args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 3L) stop("Expected a validated input, output directory and variable metadata.", call. = FALSE)
if (!requireNamespace("haven", quietly = TRUE) ||
    !requireNamespace("admiral", quietly = TRUE)) {
  stop("CTI_LIBRARY_UNAVAILABLE", call. = FALSE)
}

source <- read.csv(args[[1]], colClasses = "character", na.strings = "",
                   check.names = FALSE, stringsAsFactors = FALSE)
out <- args[[2]]
metadata <- read.csv(args[[3]], colClasses = "character", stringsAsFactors = FALSE)
dm <- data.frame(
  STUDYID = source$STUDYID, DOMAIN = "DM", USUBJID = source$USUBJID,
  SUBJID = source$SUBJID, RFSTDTC = source$RFSTDTC, RFXSTDTC = source$RFXSTDTC,
  AGE = as.numeric(source$AGE_YEARS),
  AGEU = ifelse(is.na(source$AGE_YEARS), NA_character_, "YEARS"),
  SEX = source$SEX, ARMCD = source$ARMCD, ARM = source$ARM,
  ACTARMCD = source$ACTARMCD, ACTARM = source$ACTARM, COUNTRY = source$COUNTRY
)
adsl_inputs <- data.frame(
  STUDYID = dm$STUDYID, USUBJID = dm$USUBJID, SUBJID = dm$SUBJID,
  AGE = dm$AGE, AGEU = dm$AGEU, SEX = dm$SEX,
  TRT01P = dm$ARM, TRT01A = dm$ACTARM, RFXSTDTC = dm$RFXSTDTC
)
adsl <- admiral::derive_vars_dt(adsl_inputs, new_vars_prefix = "TRTS",
                               dtc = RFXSTDTC, highest_imputation = "n")
adsl$RFXSTDTC <- NULL

write_dataset <- function(data, dataset, stem) {
  definitions <- metadata[metadata$dataset == dataset, , drop = FALSE]
  if (!identical(definitions$variable, names(data))) {
    stop("Transport column order does not match the variable metadata.", call. = FALSE)
  }
  for (column in names(data)) {
    attr(data[[column]], "label") <- definitions$label[match(column, definitions$variable)]
  }
  if (dataset == "ADSL") attr(data$TRTSDT, "format.sas") <- "DATE9."
  file <- file.path(out, paste0(stem, ".xpt"))
  dataset_label <- if (dataset == "DM") "Demographics" else "Subject-Level Analysis Dataset"
  haven::write_xpt(data, path = file, version = 5, name = dataset, label = dataset_label)
  decoded <- haven::read_xpt(file)
  if (!identical(names(decoded), names(data)) || nrow(decoded) != nrow(data)) {
    stop("Transport structure failed round-trip verification.", call. = FALSE)
  }
  for (column in names(data)) {
    # SAS transport reads blank character fields as empty strings on some runtimes.
    before <- as.character(data[[column]])
    after <- as.character(decoded[[column]])
    before[is.na(before)] <- ""
    after[is.na(after)] <- ""
    if (!identical(before, after) || !identical(attr(data[[column]], "label"), attr(decoded[[column]], "label"))) {
      stop(paste("Transport values failed round-trip verification for", dataset, column), call. = FALSE)
    }
  }
  write.csv(data, file.path(out, paste0(stem, ".csv")), row.names = FALSE, na = "")
}
write_dataset(dm, "DM", "dm")
write_dataset(adsl, "ADSL", "adsl")

summarize_participants <- function(data, scope, code = NA_character_, label = NA_character_) {
  ages <- data$AGE[!is.na(data$AGE)]
  age_count <- length(ages)
  quartiles <- if (age_count > 0L) quantile(ages, c(0.25, 0.5, 0.75), names = FALSE) else rep(NA_real_, 3L)
  data.frame(
    SCOPE = scope, ARMCD = code, ARM = label, PARTICIPANTS = nrow(data),
    AGE_OBSERVED = age_count, AGE_MISSING = sum(is.na(data$AGE)),
    AGE_MEAN = if (age_count > 0L) round(mean(ages), 2L) else NA_real_,
    AGE_SD = if (age_count > 1L) round(sd(ages), 2L) else NA_real_,
    AGE_Q1 = quartiles[[1]], AGE_MEDIAN = quartiles[[2]], AGE_Q3 = quartiles[[3]],
    SEX_F = sum(data$SEX == "F", na.rm = TRUE), SEX_M = sum(data$SEX == "M", na.rm = TRUE),
    SEX_U = sum(data$SEX == "U", na.rm = TRUE), SEX_MISSING = sum(is.na(data$SEX)),
    FIRST_TREATMENT_DATE_RECORDED = sum(!is.na(data$RFXSTDTC))
  )
}

summary_rows <- list(summarize_participants(dm, "Overall"))
planned <- dm[!is.na(dm$ARMCD), ]
arms <- unique(planned[c("ARMCD", "ARM")])
for (arm in seq_len(nrow(arms))) {
  code <- arms$ARMCD[[arm]]
  label <- arms$ARM[[arm]]
  members <- planned[planned$ARMCD == code & planned$ARM == label, ]
  summary_rows[[length(summary_rows) + 1L]] <- summarize_participants(members, "Planned arm", code, label)
}
unassigned <- dm[is.na(dm$ARMCD), ]
if (nrow(unassigned) > 0L) {
  summary_rows[[length(summary_rows) + 1L]] <- summarize_participants(unassigned, "Planned arm missing")
}
summary <- do.call(rbind, summary_rows)
missing_inputs <- data.frame(
  STUDYID = dm$STUDYID, USUBJID = dm$USUBJID,
  AGE_MISSING = is.na(dm$AGE), SEX_MISSING = is.na(dm$SEX),
  PLANNED_ARM_MISSING = is.na(dm$ARMCD), ACTUAL_ARM_MISSING = is.na(dm$ACTARMCD),
  FIRST_TREATMENT_DATE_MISSING = is.na(dm$RFXSTDTC)
)
write.csv(summary, file.path(out, "participant-summary.csv"), row.names = FALSE, na = "")
write.csv(missing_inputs, file.path(out, "missing-inputs.csv"), row.names = FALSE, na = "")

versions <- data.frame(
  component = c("R", "haven", "admiral"),
  version = c(as.character(getRversion()), as.character(packageVersion("haven")),
              as.character(packageVersion("admiral")))
)
write.csv(versions, file.path(out, "r-runtime.csv"), row.names = FALSE)
