# Independent base-R check of the released duration and risk tables.
args <- commandArgs(trailingOnly = TRUE)
stopifnot(length(args) == 1)
data <- read.csv(args[[1]], stringsAsFactors = FALSE)
test <- subset(data, split == 'test' & model_name == 'design_task_selected')
stopifnot(nrow(test) == 8299, anyDuplicated(test$nct_id) == 0)
alerts <- test$prolonged_probability >= 0.50
events <- test$actual_prolonged == 1
errors <- test$predicted_duration_days - test$actual_duration_days
stopifnot(sum(events & alerts) == 55, sum(events & !alerts) == 211,
          sum(!events & alerts) == 256, round(mean(abs(errors)), 2) == 244.26)
bands <- cut(test$actual_duration_days, c(0, 180, 365, 730, 1825), include.lowest=TRUE)
print(data.frame(band = levels(bands), trials = as.integer(table(bands)),
                 mae_days = as.numeric(tapply(abs(errors), bands, mean))))
cat(sprintf('n=%d, MAE=%.2f days, sensitivity=%.2f%%, precision=%.2f%%\n',
            nrow(test), mean(abs(errors)), 100*sum(events & alerts)/sum(events),
            100*sum(events & alerts)/sum(alerts)))
