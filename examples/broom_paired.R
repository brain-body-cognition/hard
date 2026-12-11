# Native broom row with information retained by the fitted htest object.
x <- read.csv("examples/data/paired_demo.csv")
fit <- t.test(x$B, x$A, paired=TRUE)
row <- broom::tidy(fit)
row$conf.level <- attr(fit$conf.int, "conf.level")
row$null.value <- unname(fit$null.value)
row$n_pairs <- sum(complete.cases(x$A,x$B))
write.csv(row, "broom_paired.csv", row.names=FALSE)
