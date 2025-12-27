# Import libraries
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_squared_error, r2_score, mean_absolute_error
import numpy as np
from xgboost import XGBRegressor
from sklearn.impute import SimpleImputer
import warnings
warnings.filterwarnings('ignore')

# Load the dataset
data_2022 = pd.read_excel("training_data-2022.xlsx")
data_2023 = pd.read_excel("training_data-2023.xlsx")
data_2024 = pd.read_excel("training_data-2024.xlsx")
data_2025 = pd.read_excel("training_data-2025.xlsx")

# Season
data_2022["Season"] = 2022
data_2023["Season"] = 2023
data_2024["Season"] = 2024
data_2025["Season"] = 2025

historic_data = pd.concat([data_2023, data_2024, data_2025])

# To datetime
historic_data['GAME_DATE'] = pd.to_datetime(historic_data['GAME_DATE'], format='%b %d, %Y')

# Opponent
historic_data["opponent"] = historic_data["MATCHUP"].str[-3:]

# Arrange by player & date
historic_data = historic_data.sort_values(by=["PLAYER", "GAME_DATE"]).reset_index(drop=True)

# Add Features: Yearly averages
stats = ['MIN', 'FGM', 'FGA', 'FG_PCT', 'FG3M', 'FG3A',
         'FG3_PCT', 'FTM', 'FTA', 'FT_PCT', 'OREB', 'DREB', 'REB', 'AST', 'STL',
         'BLK', 'TOV', 'PF']

for stat in stats+["PTS"]:
    historic_data[f'CumulativeAvg_{stat}'] = historic_data.groupby(['Season', 'PLAYER'])[stat].expanding().mean().reset_index(level=[0, 1], drop=True)

for stat in stats+["PTS"]:
    historic_data[f'CumulativeAvg_{stat}'] = historic_data.groupby(['Season', 'PLAYER'])[f'CumulativeAvg_{stat}'].shift(1).round(2)

# remove columns
model_data = historic_data.drop(stats, axis=1)

# remove Player
model_data = model_data.drop(['PLAYER', "MATCHUP", "GAME_DATE"], axis=1)

# character columns to dummy
dummy_variables = ["opponent"]
model_data = pd.get_dummies(model_data, columns=dummy_variables)

# impute NAs with mean
imputer = SimpleImputer(strategy='mean')
model_data = pd.DataFrame(imputer.fit_transform(model_data), columns=model_data.columns)

### Model
# Splitting data
X = model_data.drop(['PTS'], axis=1)
y = model_data['PTS']

X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=0)

# Run XGBRegression
model = XGBRegressor(
    booster='gbtree',              
    objective='reg:squarederror',  
    learning_rate=0.3,             
    n_estimators=100,              
    max_depth=6,                   
    min_child_weight=1,            
    subsample=1.0,                 
    colsample_bytree=1.0,         
    gamma=0,                      
    reg_alpha=0,                  
    reg_lambda=1,                 
    scale_pos_weight=1,             
    early_stopping_rounds=None,
    random_state=0)
model.fit(X_train, y_train)

# Predictions
y_pred = model.predict(X)

# Model features
model_features = model.get_booster().feature_names

# Metrics
print("Number of points:")
print("Mean Squared Error:", mean_squared_error(y, y_pred))
print("Mean Absolute Error:", mean_absolute_error(y, y_pred))
print("R-squared:", r2_score(y, y_pred))
print("")

# Get feature importances
importances = model.feature_importances_

# Print importances along with corresponding feature names
feature_names = X.columns
importances_df = pd.DataFrame({'Feature': feature_names, 'Importance': importances})
#print(importances_df.sort_values(by='Importance', ascending=False).head(10))

# Read the new data for predictions
data_to_predict = pd.read_excel("example_input.xlsx")

# Merge on player with past data
data_to_predict = data_to_predict.merge(historic_data.drop(columns=['opponent']).drop_duplicates(subset=['PLAYER'], keep='last'), on=['PLAYER'], how='left')

players = data_to_predict["PLAYER"]
data_to_predict = data_to_predict.drop(['PLAYER'], axis=1)

# character columns to dummy
dummy_variables = ['opponent']
data_to_predict = pd.get_dummies(data_to_predict, columns=dummy_variables)

# Expected columns
for column in model_features:
    if column not in data_to_predict.columns:
        data_to_predict[column] = 0

# Rearange columns
data_to_predict = data_to_predict[model_features]

# Make new predictions
predictions = model.predict(data_to_predict)

# For excel export
empty_dataframe = pd.DataFrame()

for i, prediction in enumerate(predictions):
    filtered_columns = data_to_predict.columns[data_to_predict.columns.str.contains("opponent")]
    opponent = data_to_predict.iloc[i][filtered_columns]
    opponent = opponent[opponent == 1]
    opponent = opponent.index[0].replace("opponent_", "")
    
    print("Player {} will score {:.1f} against opponent {}.".format(players[i], round(prediction, 2), opponent))
    
    # For excel export
    row_data = {'Player': players[i], 'Opponent': opponent, 'Points': prediction}
    empty_dataframe = pd.concat([empty_dataframe, pd.DataFrame([row_data])], ignore_index=True)

empty_dataframe.to_excel("predictions.xlsx", index=False)