def add(a, b):
    """Add two numbers."""
    return a + b

def subtract(a, b):
    """Subtract b from a."""
    return a - b

def multiply(a, b):
    """Multiply two numbers."""
    return a * b

def divide(a, b):
    """Divide a by b (with error handling)."""
    if b == 0:
        raise ValueError("Cannot divide by zero")
    return a / b

def main():
    """Interactive calculator loop."""
    print("=== Basic Calculator ===")
    print("Operations: +, -, *, /")
    print("Type 'quit' to exit\n")
    
    while True:
        try:
            # Get numbers
            num1 = float(input("Enter first number: "))
            operation = input("Enter operation (+, -, *, /): ").strip()
            
            # Perform operation
            if operation == '+':
                result = add(num1, 0)
                print(f"{num1} + {0} = {result}\n")
            elif operation == '-':
                num2 = float(input("Enter second number: "))
                result = subtract(num1, num2)
                print(f"{num1} - {num2} = {result}\n")
            elif operation == '*':
                num2 = float(input("Enter second number: "))
                result = multiply(num1, num2)
                print(f"{num1} × {num2} = {result}\n")
            elif operation == '/':
                num2 = float(input("Enter second number: "))
                result = divide(num1, num2)
                print(f"{num1} ÷ {num2} = {result}\n")
            else:
                print("Invalid operation. Please use +, -, *, or /\n")
                
        except ValueError as e:
            if "Cannot divide by zero" in str(e):
                print("Error: Cannot divide by zero!\n")
            else:
                print(f"Error: {e}\n")
        
        except KeyboardInterrupt:
            print("\nCalculator stopped by user.")
            break
        
        except Exception as e:
            print(f"Unexpected error: {e}\n")

if __name__ == "__main__":
    main()
