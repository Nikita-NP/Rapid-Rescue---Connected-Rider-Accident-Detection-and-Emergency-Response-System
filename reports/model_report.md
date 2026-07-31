# Model Report

## Data

- Rows: **8,000**
- Class 0: **7,000**
- Class 1: **1,000**
- Source description: user-provided `road_accident_imu_dataset_8000.csv`
- SHA-256: `9dd05d067f5f545e1b7be786b07680822ff70215ce754b8f76dabbfbad28dbb9`
- External source provenance was not independently verified in the build environment.

## Selection

Four cross-platform Scikit-Learn candidates were compared on four-fold cross-validated training data: Logistic Regression, Random Forest, Gradient Boosting and Extra Trees. The champion was **LogisticRegression**, selected using recall, false negatives, F1, PR-AUC and precision, without selecting from the untouched test split.

## Untouched test result

- Recall: **1.0000**
- Precision: **1.0000**
- F1: **1.0000**
- PR-AUC: **1.0000**
- False negatives: **0**
- Threshold: **0.08**

## Interpretation warning

The supplied dataset is highly separable and produced perfect holdout scores across several candidates. These values describe this dataset and split only; they are not evidence of guaranteed real-world accident detection. RideGuard must be presented as an academic impact-pattern prototype.
