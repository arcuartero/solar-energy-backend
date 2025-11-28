import json
import boto3
import pandas as pd
from io import StringIO
from datetime import datetime

# Import functions from battery_analysis
from battery_analysis import (
    simulate_battery,
    monthly_summary,
    get_current_state,
    get_additional_selfconsumption,
    get_total_gain
)

# Configuration
S3_BUCKET_NAME = "your-bucket-name"  # TODO: Replace with your S3 bucket name
API_BASE_URL = "https://your-api-id.execute-api.region.amazonaws.com/prod"  # TODO: Replace with your API Gateway URL
NETTED_PROFILE_KEY = "NettedProfile.csv"
MWSOLAR_KEY = "MWSolar.csv"

# Initialize S3 client
s3_client = boto3.client('s3')


def load_data_from_s3():
    """
    Load NettedProfile.csv and MWSolar.csv from S3 bucket.
    
    Returns:
    - Tuple of (netted_df, price_df)
    """
    # Load NettedProfile.csv
    netted_obj = s3_client.get_object(Bucket=S3_BUCKET_NAME, Key=NETTED_PROFILE_KEY)
    netted_df = pd.read_csv(StringIO(netted_obj['Body'].read().decode('utf-8')))
    netted_df['timestamp'] = pd.to_datetime(netted_df['timestamp'])
    
    # Load MWSolar.csv
    price_obj = s3_client.get_object(Bucket=S3_BUCKET_NAME, Key=MWSOLAR_KEY)
    price_df = pd.read_csv(StringIO(price_obj['Body'].read().decode('utf-8')))
    
    return netted_df, price_df


def prepare_daily_profile_data(netted_df, sample_date='2022-07-15'):
    """
    Prepare daily consumption and production profile data for a single day.
    
    Parameters:
    - netted_df: Full dataframe with netted profile data
    - sample_date: Date to extract (default: summer day 2022-07-15)
    
    Returns:
    - Dict with daily profile arrays
    """
    # Filter data for the specific day
    daily_df = netted_df[netted_df['timestamp'].dt.date == pd.to_datetime(sample_date).date()].copy()
    
    if len(daily_df) == 0:
        # If no data for that day, return empty arrays
        return {
            'timestamps': [],
            'excessConsumption': [],
            'excessProduction': []
        }
    
    # Convert excess consumption to positive values for display
    # (excesscons is negative, so multiply by -1)
    daily_profile = {
        'timestamps': daily_df['timestamp'].dt.strftime('%H:%M').tolist(),
        'excessConsumption': (-daily_df['excesscons']).round(4).tolist(),
        'excessProduction': daily_df['excessprod'].round(4).tolist()
    }
    
    return daily_profile


def prepare_chart_data(result_df, summary_df, netted_df, monthly_fee, sample_date='2022-07-15'):
    """
    Prepare data arrays for frontend charting.
    
    Parameters:
    - result_df: Battery simulation results
    - summary_df: Monthly summary dataframe
    - netted_df: Original netted profile data
    - monthly_fee: Monthly fee value
    - sample_date: Date for daily profile (default: summer day)
    
    Returns:
    - Dict with chart data arrays
    """
    # Battery state chart data
    battery_chart = {
        'timestamps': result_df['timestamp'].dt.strftime('%Y-%m-%d %H:%M:%S').tolist(),
        'batteryState': result_df['battery'].round(4).tolist()
    }
    
    # Financial breakdown chart data
    combined_gain = (summary_df['gain_not_drawing_euros'] + summary_df['stored_value_variation_euros']).round(2).tolist()
    
    financial_chart = {
        'months': summary_df['month_year'].tolist(),
        'lossNotInjecting': summary_df['loss_not_injecting_euros'].round(2).tolist(),
        'combinedGain': combined_gain,
        'monthlyFee': [-monthly_fee] * len(summary_df),
        'totalGain': summary_df['total_gain_euros'].round(2).tolist()
    }
    
    # Daily profile chart data
    daily_profile_chart = prepare_daily_profile_data(netted_df, sample_date)
    
    return {
        'batteryChart': battery_chart,
        'financialChart': financial_chart,
        'dailyProfileChart': daily_profile_chart
    }


def lambda_handler_init(event, context):
    """
    Lambda handler for initial page load.
    Returns data for the full available date range.
    
    Endpoint: GET /init
    """
    try:
        # Load data from S3
        netted_df, price_df = load_data_from_s3()
        
        # Get date range from data
        start_date = netted_df['timestamp'].min().strftime('%Y-%m-%d')
        end_date = netted_df['timestamp'].max().strftime('%Y-%m-%d')
        
        # Default parameters
        monthly_fee = 10  # euros
        grid_price = 13  # cents/kWh
        max_capacity = 500  # kWh
        
        # Run simulation
        result_df = simulate_battery(netted_df, start_date=start_date, end_date=end_date, max_capacity=max_capacity)
        summary_df = monthly_summary(result_df, price_df, monthly_fee, grid_price=grid_price)
        
        # Calculate metrics
        current_state = get_current_state(result_df)
        additional_selfconsumption = get_additional_selfconsumption(summary_df)
        total_gain = get_total_gain(summary_df)
        
        # Prepare chart data (including daily profile for a summer day)
        chart_data = prepare_chart_data(result_df, summary_df, netted_df, monthly_fee, sample_date='2022-07-15')
        
        # Prepare response
        response_data = {
            'dateRange': {
                'start': start_date,
                'end': end_date
            },
            'metrics': {
                'currentBatteryState': round(current_state, 2),
                'additionalSelfConsumption': round(additional_selfconsumption, 2),
                'totalGain': round(total_gain, 2)
            },
            'monthlySummary': summary_df.to_dict('records'),
            'chartData': chart_data
        }
        
        return {
            'statusCode': 200,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps(response_data)
        }
        
    except Exception as e:
        return {
            'statusCode': 500,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({
                'error': str(e)
            })
        }


def lambda_handler_timeframe(event, context):
    """
    Lambda handler for timeframe change.
    Accepts start_date and end_date parameters.
    
    Endpoint: POST /simulate
    Body: {
        "start_date": "YYYY-MM-DD",
        "end_date": "YYYY-MM-DD",
        "monthly_fee": 10 (optional),
        "grid_price": 13 (optional),
        "max_capacity": 500 (optional)
    }
    """
    try:
        # Parse request body
        body = json.loads(event.get('body', '{}'))
        start_date = body.get('start_date')
        end_date = body.get('end_date')
        monthly_fee = body.get('monthly_fee', 10)
        grid_price = body.get('grid_price', 13)
        max_capacity = body.get('max_capacity', 500)
        
        # Validate inputs
        if not start_date or not end_date:
            return {
                'statusCode': 400,
                'headers': {
                    'Content-Type': 'application/json',
                    'Access-Control-Allow-Origin': '*'
                },
                'body': json.dumps({
                    'error': 'start_date and end_date are required'
                })
            }
        
        # Load data from S3
        netted_df, price_df = load_data_from_s3()
        
        # Run simulation
        result_df = simulate_battery(netted_df, start_date=start_date, end_date=end_date, max_capacity=max_capacity)
        summary_df = monthly_summary(result_df, price_df, monthly_fee, grid_price=grid_price)
        
        # Calculate metrics
        current_state = get_current_state(result_df)
        additional_selfconsumption = get_additional_selfconsumption(summary_df)
        total_gain = get_total_gain(summary_df)
        
        # Prepare chart data (including daily profile for a summer day)
        chart_data = prepare_chart_data(result_df, summary_df, netted_df, monthly_fee, sample_date='2022-07-15')
        
        # Prepare response
        response_data = {
            'dateRange': {
                'start': start_date,
                'end': end_date
            },
            'parameters': {
                'monthlyFee': monthly_fee,
                'gridPrice': grid_price,
                'maxCapacity': max_capacity
            },
            'metrics': {
                'currentBatteryState': round(current_state, 2),
                'additionalSelfConsumption': round(additional_selfconsumption, 2),
                'totalGain': round(total_gain, 2)
            },
            'monthlySummary': summary_df.to_dict('records'),
            'chartData': chart_data
        }
        
        return {
            'statusCode': 200,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps(response_data)
        }
        
    except Exception as e:
        return {
            'statusCode': 500,
            'headers': {
                'Content-Type': 'application/json',
                'Access-Control-Allow-Origin': '*'
            },
            'body': json.dumps({
                'error': str(e)
            })
        }
