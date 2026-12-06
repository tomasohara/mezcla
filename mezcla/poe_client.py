#! /usr/bin/env python3
#
# POE client written with the help of POE - Updated for OpenAI-compatible API
#
# Example usage:
#   client = POEClient(base_url="https://api.poe.com/v1", api_key="your_api_key")
#   response = client.ask(model="gpt-3.5-turbo", question="What is the capital of France?")
#   print(response)
#
# Image generation notes (added via Claude Code using Claude Fable 5.2):
# - Image bots such as Nano-Banana-2-Lite are invoked via chat completions like LLMs,
#   returning text with links to the generated images (e.g., markdown image plus bare URL).
# - Bot-specific parameters are top-level fields in the request (e.g., aspect_ratio);
#   see the parameters given in the model listing (i.e., --list-models).
# - See https://creator.poe.com/docs/external-applications/openai-compatible-api.
#

"""
A Python client for interacting with POE (Platform for Open Exploration) LLMs via OpenAI-compatible API.
This module provides a class for basic Q&A functionality and extensibility for advanced features.

Sample usage:
    POE_API="123...xyz" {script} --command "What is the color of MAGA?"

    POE_API="zyx...321" {script} --command "pastel lighthouse at dusk" --image-file lighthouse.jpg

    OPENAI_API_KEY="FEDCBA...789" {script} --command "Taxco de Alarcón panorama" --image-file taxco-mexico.png

Set POE_PROVIDER to "poe" or "openai" to choose explicitly; when both keys
are set, POE is the default. OPENAI_MODEL, OPENAI_IMAGE_MODEL, and
OPENAI_IMAGE_QUALITY configure the OpenAI models and image quality.
POE_TIMEOUT and POE_IMAGE_TIMEOUT apply to both providers.
For programmatic use, select OpenAI with POEClient(provider="openai").
Use --image-quality to override the provider's default image quality.
Use --reference-image with --image-file to edit an existing image.
"""

# Standard modules
from typing import Any, Dict, Optional, List
import base64
import json
import mimetypes

# Installed modules
import requests

# Local modules
# TODO: def mezcla_import(name): ... components = eval(name).split(); ... import nameN-1.nameN as nameN
from mezcla import debug
from mezcla import glue_helpers as gh
from mezcla.main import Main
from mezcla.my_regex import my_re
from mezcla import system


# Environment options
POE_API = system.getenv_value(
    "POE_API", None,
    desc="API key for Platform for Open Exploration (POE)")
OPENAI_API_KEY = system.getenv_value(
    "OPENAI_API_KEY", None,
    desc="API key for OpenAI")
POE_PROVIDER = system.getenv_text(
    "POE_PROVIDER", ("openai" if OPENAI_API_KEY and not POE_API else "poe"),
    desc="API provider: poe or openai")
OPENAI_URL = system.getenv_text(
    "OPENAI_URL", "https://api.openai.com/v1",
    desc="Base URL for OpenAI API")
OPENAI_MODEL = system.getenv_value(
    "OPENAI_MODEL", "gpt-4.1-mini",
    desc="Default model for OpenAI chat")
OPENAI_IMAGE_MODEL = system.getenv_value(
    "OPENAI_IMAGE_MODEL", "gpt-image-2",
    desc="Default model for OpenAI image generation")
OPENAI_IMAGE_QUALITY = system.getenv_value(
    "OPENAI_IMAGE_QUALITY", "low",
    desc="Default quality for OpenAI image generation")
# TODO: find out why POE_MODEL default was disabled (see git log)
POE_MODEL = system.getenv_value(
    ## OLD: "POE_MODEL", ("GPT-4.1-nano" if POE_API else None),
    "POE_MODEL", ("GPT-4.1-mini" if POE_API else None),
    desc="Default model for POE")
POE_URL = system.getenv_text(
    "POE_URL", "https://api.poe.com/v1",
    desc="Base URL for POE API")
POE_TIMEOUT = system.getenv_float(
    "POE_TIMEOUT", 30,
    desc="Timeout for POE API call")
POE_IMAGE_MODEL = system.getenv_value(
    ## OLD: "POE_IMAGE_MODEL", "Nano-Banana-2-Lite",
    "POE_IMAGE_MODEL", "GPT-Image-2",
    desc="Default model (i.e., bot) for POE image generation")
## OLD:
## POE_IMAGE_QUALITY = system.getenv_value(
##     "POE_IMAGE_QUALITY", "low",
##     desc="Default quality for POE image generation")
## BAD: IS_GPT_IMAGE_MODEL = bool(my_re.search("GPT-Image", POE_MODEL, flags=my_re.IGNORECASE) if POE_MODEL else False)
IS_GPT_IMAGE_MODEL = bool(my_re.search("GPT-Image", POE_IMAGE_MODEL, flags=my_re.IGNORECASE) if POE_IMAGE_MODEL else False)
POE_IMAGE_QUALITY = system.getenv_value(
    "POE_IMAGE_QUALITY", ("low" if IS_GPT_IMAGE_MODEL else None),
    desc="Default quality for POE image generation")
POE_IMAGE_TIMEOUT = system.getenv_float(
    "POE_IMAGE_TIMEOUT", 120,
    desc="Timeout for POE image generation API call")

# Constants
IMAGE_DATA_PREFIX = "data:image/"


def extract_image_urls(content: str) -> List[str]:
    """Return unique URLs for images in CONTENT text of image bot response
    Note: Uses markdown image links if any; otherwise falls back to bare URLs."""
    # Added via Claude Code using Claude Fable 5.2
    # ex: "![lighthouse](https://cdn.net/image/abc?w=8&h=8)\n\nhttps://cdn.net/image/abc?w=8&h=8" => ["https://cdn.net/image/abc?w=8&h=8"]
    urls = my_re.findall(r"!\[[^\]]*\]\((https?://[^\s\)]+)\)", content or "")
    if not urls:
        urls = my_re.findall(r"https?://[^\s\)\]>\"']+", content or "")
    # note: drops duplicates as well as punctuation trailing bare URLs
    result = list(dict.fromkeys(url.rstrip(".,;:") for url in urls))
    debug.trace(6, f"extract_image_urls({content!r}) => {result}")
    return result


def image_file_data_url(filename: str) -> str:
    """Encode an image file as a data URL, identifying common formats by their content."""
    with open(filename, "rb") as image_stream:
        image_data = image_stream.read()
    if not image_data:
        raise ValueError("image file is empty")
    if image_data.startswith(b"\x89PNG\r\n\x1a\n"):
        media_type = "image/png"
    elif image_data.startswith(b"\xff\xd8\xff"):
        media_type = "image/jpeg"
    elif image_data.startswith(b"RIFF") and image_data[8:12] == b"WEBP":
        media_type = "image/webp"
    elif image_data.startswith((b"GIF87a", b"GIF89a")):
        media_type = "image/gif"
    else:
        media_type, encoding = mimetypes.guess_type(filename)
        if encoding or not media_type or not media_type.startswith("image/"):
            raise ValueError("cannot determine image type from content or filename")
    return f"data:{media_type};base64,{base64.b64encode(image_data).decode('ascii')}"


class POEClient:
    """
    A Python client for interacting with POE LLMs via OpenAI-compatible API.
    Supports basic Q&A functionality and is designed to be extensible.
    """

    ## OLD: def __init__(self, base_url: Optional[str] = None, api_key: Optional[str] = None, timeout: Optional[float] = None, model: Optional[str] = None):
    def __init__(self, base_url: Optional[str] = None, api_key: Optional[str] = None,
                 timeout: Optional[float] = None, model: Optional[str] = None,
                 provider: Optional[str] = None):
        """
        Initialize the client with the base URL of the POE API and an API key.

        Args:
            base_url (str): The base URL of the POE API.
            api_key (str): The API key for authentication.
            timeout (float): Timeout for HTTP requests in seconds (e.g., 30).
            model (str): Default model to use.
            provider (str): API provider ("poe" or "openai").
        """
        ## OLD: debug.trace_expr(6, base_url, api_key, timeout, model,
        debug.trace_expr(6, base_url, api_key, timeout, model, provider,
                         prefix="in __init__: ")
        self.provider = (provider or POE_PROVIDER).lower()
        if self.provider not in ("poe", "openai"):
            raise ValueError(f"Unsupported API provider: {self.provider}")
        if base_url is None:
            ## OLD: base_url = POE_URL
            base_url = OPENAI_URL if self.provider == "openai" else POE_URL
        self.base_url = base_url.rstrip("/")
        if api_key is None:
            ## OLD: api_key = POE_API
            api_key = OPENAI_API_KEY if self.provider == "openai" else POE_API
        self.api_key = api_key
        if timeout is None:
            timeout = POE_TIMEOUT
        self.timeout = timeout
        if model is None:
            ## OLD: debug.assertion(POE_MODEL)
            ## OLD: model = POE_MODEL
            model = OPENAI_MODEL if self.provider == "openai" else POE_MODEL
        self.model = model
        self.headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        debug.trace_object(5, self, label=f"{self.__class__.__name__} instance")

    def _send_request(
        ## OLD: self, endpoint: str, payload: Optional[Dict[str, Any]] = None, method: str = "POST"
        self, endpoint: str, payload: Optional[Dict[str, Any]] = None, method: str = "POST",
        timeout: Optional[float] = None
    ) -> Dict[str, Any]:
        """
        Internal method to send a request to the POE API.

        Args:
            endpoint (str): The API endpoint (relative to the base URL).
            payload (Optional[Dict[str, Any]]): The request payload (optional).
            method (str): The HTTP method ("POST" or "GET").
            timeout (Optional[float]): Timeout in seconds (uses client default if None).

        Returns:
            Dict[str, Any]: The API response as a dictionary.

        Raises:
            RuntimeError: If the request fails due to an HTTP or connection error.
        """
        ## OLD:
        ## debug.trace_expr(5, endpoint, payload, method,
        ##                  prefix="in _send_request: ")
        
        url = f"{self.base_url}/{endpoint}"
        if timeout is None:
            timeout = self.timeout
        debug.trace_expr(5, endpoint, payload, method, timeout, url,
                         prefix="in _send_request: ")
        
        try:
            if method.upper() == "POST":
                response = requests.post(
                    ## OLD: url, headers=self.headers, json=payload, timeout=self.timeout
                    url, headers=self.headers, json=payload, timeout=timeout
                )
            elif method.upper() == "GET":
                response = requests.get(
                    ## OLD: url, headers=self.headers, params=payload, timeout=self.timeout
                    url, headers=self.headers, params=payload, timeout=timeout
                )
            else:
                raise ValueError(f"Unsupported HTTP method: {method}")
            
            debug.trace_object(6, response)
            response.raise_for_status()  # Raise HTTPError for bad responses (4xx and 5xx)
            
            result = response.json()
            debug.trace(5, f"_send_request() => {result}")
            return result
            
        except requests.exceptions.HTTPError as http_err:
            debug.raise_exception(6)
            error_details = ""
            try:
                error_response = http_err.response.json()
                error_details = f" - {error_response}"
            except:
                pass
            raise RuntimeError(
                f"HTTP error occurred: {http_err.response.status_code} {http_err.response.reason}{error_details}"
            ) from http_err
        except requests.exceptions.RequestException as req_err:
            debug.raise_exception(6)
            raise RuntimeError(f"Error in API request: {req_err}") from req_err

    def ask(self, question: str, model: Optional[str] = None, context: Optional[str] = None, 
            temperature: float = 0.7, max_tokens: Optional[int] = None) -> str:
        """
        Send a question to the specified model with optional context using OpenAI chat completions format.

        Args:
            question (str): The question to ask the model.
            model (Optional[str]): The name of the model to use (uses default if None).
            context (Optional[str]): Additional context for the model (optional).
            temperature (float): Controls randomness in the response (0.0 to 2.0).
            max_tokens (Optional[int]): Maximum number of tokens in the response.

        Returns:
            str: The model's response.
        """
        debug.trace_expr(6, model, question, context, temperature, max_tokens,
                         prefix="in ask: ")
        
        if model is None:
            model = self.model
            
        messages = []
        if context:
            messages.append({"role": "system", "content": context})
        messages.append({"role": "user", "content": question})
        
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
        }
        
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens

        response = self._send_request("chat/completions", payload)
        
        # Extract the response content from OpenAI format
        try:
            result = response["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as e:
            debug.trace(4, f"Unexpected response format:\n\t{response}\n\t{e}")
            result = response.get("output", str(response))
        debug.trace(5, f"ask() => {result}")
        return result

    def create_chat_completion(self, messages: List[Dict[str, str]], model: Optional[str] = None,
                              temperature: float = 0.7, max_tokens: Optional[int] = None,
                              stream: bool = False, **kwargs) -> Dict[str, Any]:
        """
        Create a chat completion using the OpenAI chat completions format.

        Args:
            messages (List[Dict[str, str]]): List of messages in OpenAI format.
            model (Optional[str]): The name of the model to use.
            temperature (float): Controls randomness in the response.
            max_tokens (Optional[int]): Maximum number of tokens in the response.
            stream (bool): Whether to stream the response (not yet implemented).
            **kwargs: Additional parameters to pass to the API.

        Returns:
            Dict[str, Any]: The complete API response.
        """
        debug.trace_expr(6, messages, model, temperature, max_tokens, stream,
                         prefix="in create_chat_completion: ")
        
        if model is None:
            model = self.model
            
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            **kwargs
        }
        
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
            
        if stream:
            payload["stream"] = stream
            # TODO: Implement streaming support
            debug.trace(3, "Warning: Streaming not yet implemented")

        result = self._send_request("chat/completions", payload)
        debug.trace(5, f"create_chat_completion() => {result}")
        return result

    def list_models(self) -> Dict[str, Any]:
        """
        List available models.

        Returns:
            Dict[str, Any]: The list of available models.
        """
        debug.trace(5, "in list_models")
        return self._send_request("models", method="GET")

    def call_function(self, function_name: str, arguments: Dict[str, Any], 
                     model: Optional[str] = None, context: Optional[str] = None) -> Any:
        """
        Call a specific function using function calling in chat completions.

        Args:
            function_name (str): The name of the function to call.
            arguments (Dict[str, Any]): The arguments for the function.
            model (Optional[str]): The name of the model to use.
            context (Optional[str]): Additional context for the function call.

        Returns:
            Any: The function's output.
        """
        debug.trace_expr(6, model, function_name, arguments, context,
                         prefix="in call_function: ")
        
        if model is None:
            model = self.model

        messages = []
        if context:
            messages.append({"role": "system", "content": context})
        messages.append({
            "role": "user", 
            "content": f"Please call the function {function_name} with these arguments: {arguments}"
        })

        # Define the function for function calling
        functions = [{
            "name": function_name,
            "description": f"Call the {function_name} function",
            "parameters": {
                "type": "object",
                "properties": {key: {"type": "string"} for key in arguments.keys()},
                "required": list(arguments.keys())
            }
        }]

        payload = {
            "model": model,
            "messages": messages,
            "functions": functions,
            "function_call": {"name": function_name}
        }

        response = self._send_request("chat/completions", payload)
        
        try:
            function_call = response["choices"][0]["message"].get("function_call")
            if function_call:
                response = function_call.get("arguments", {})
            else:
                response = response["choices"][0]["message"]["content"]
        except (KeyError, IndexError):
            response = response.get("output")
        
        debug.trace(5, f"call_function() => {response}")
        return response

    def extend(self, extension_name: str, params: Dict[str, Any], model: Optional[str] = None) -> Dict[str, Any]:
        """
        Extend the model's capabilities using chat completions with custom instructions.

        Args:
            extension_name (str): The name of the extension to apply.
            params (Dict[str, Any]): Parameters for the extension.
            model (Optional[str]): The name of the model to use.

        Returns:
            Dict[str, Any]: The extension's result.
        """
        debug.trace_expr(5, model, extension_name, params,
                         prefix="in extend: ")
        
        if model is None:
            model = self.model

        # Convert extension call to a chat completion
        system_message = f"You are operating in {extension_name} mode with the following parameters: {params}"
        user_message = f"Please process this request using the {extension_name} extension."

        messages = [
            {"role": "system", "content": system_message},
            {"role": "user", "content": user_message}
        ]

        response = self.create_chat_completion(messages, model=model)
        debug.trace(5, f"extend() => {response}")
        return response

    def download_image(self, url: str, timeout: Optional[float] = None) -> bytes:
        """
        Download image at URL, as returned in the response of an image bot.

        Args:
            url (str): The URL for the image (e.g., at POE content delivery network).
            timeout (Optional[float]): Timeout in seconds (uses image default if None).

        Returns:
            bytes: The image data or empty if a problem occurred.
        """
        # Added via Claude Code using Claude Fable 5.2
        # note: no authorization header as the image is hosted outside of the API proper
        debug.trace(6, f"in download_image({url!r}, {timeout})")
        if timeout is None:
            timeout = POE_IMAGE_TIMEOUT
        result = b""
        try:
            response = requests.get(url, timeout=timeout)
            response.raise_for_status()
            result = response.content
        except requests.exceptions.RequestException:
            system.print_exception_info(f"download_image {url!r}")
        debug.trace(5, f"download_image() => {gh.elide(result)!r}")
        return result

    ## OLD:
    ## def generate_image(self, prompt: str, model: Optional[str] = None, image_b64: Optional[str] = None,
    ## timeout: Optional[float] = None, **kwargs) -> List[str]:
    def generate_image(self, prompt: str, model: Optional[str] = None, image_b64: Optional[str] = None,
                       timeout: Optional[float] = None, quality: Optional[str] = None, **kwargs) -> List[str]:
        """
        Generate image(s) for the prompt via image bot, optionally based on input image.

        Args:
            prompt (str): Description of the desired image (or of the edit for input image).
            model (Optional[str]): The name of the image bot (uses POE_IMAGE_MODEL if None).
                OpenAI uses OPENAI_IMAGE_MODEL instead.
            image_b64 (Optional[str]): Input image as base64, optionally as data URL.
            quality (Optional[str]): Image quality tier (e.g., "low", "medium", or "high").
            timeout (Optional[float]): Timeout in seconds (uses POE_IMAGE_TIMEOUT if None).
            **kwargs: Bot-specific parameters (e.g., aspect_ratio="16:9").

        Returns:
            List[str]: The image(s) encoded in base64 using format from bot (e.g., JPEG);
            empty if none generated (e.g., prompt rejected).
        """
        # Added via Claude Code using Claude Fable 5.2
        debug.trace_expr(6, prompt, model, gh.elide(image_b64), quality, timeout, kwargs,
                         prefix="in generate_image: ")
        if model is None:
            ## OLD: model = POE_IMAGE_MODEL
            model = OPENAI_IMAGE_MODEL if self.provider == "openai" else POE_IMAGE_MODEL
        if quality is None:
            ## OLD: quality = POE_IMAGE_QUALITY
            quality = OPENAI_IMAGE_QUALITY if self.provider == "openai" else POE_IMAGE_QUALITY
        if timeout is None:
            timeout = POE_IMAGE_TIMEOUT

        if self.provider == "openai":
            payload = {"model": model, "prompt": prompt, **kwargs}
            if quality is not None:
                payload["quality"] = quality
            endpoint = "images/generations"
            if image_b64:
                image_url = image_b64
                if not image_url.startswith(IMAGE_DATA_PREFIX):
                    image_url = f"{IMAGE_DATA_PREFIX}png;base64,{image_b64}"
                payload["images"] = [{"image_url": image_url}]
                endpoint = "images/edits"
            response = self._send_request(endpoint, payload, timeout=timeout)
            try:
                images = [item["b64_json"] for item in response["data"]]
                if not images or any(not isinstance(image, str) or not image for image in images):
                    raise ValueError("No base64 images returned")
            except (KeyError, TypeError, ValueError) as error:
                raise RuntimeError("Unexpected OpenAI image response") from error
            debug.trace(5, f"generate_image() => {[gh.elide(i) for i in images]}")
            return images

        # Format request with optional input image
        content: Any = prompt
        if image_b64:
            image_url = image_b64
            if not image_url.startswith(IMAGE_DATA_PREFIX):
                image_url = f"{IMAGE_DATA_PREFIX}png;base64,{image_b64}"
            content = [{"type": "text", "text": prompt},
                       {"type": "image_url", "image_url": {"url": image_url}}]
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": content}],
            "stream": False,
            **kwargs
        }
        if quality is not None:
            payload["quality"] = quality
        response = self._send_request("chat/completions", payload, timeout=timeout)

        # Extract the image links from response text and download them
        # note: the links are downloaded right away in case they expire
        try:
            response_text = response["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            debug.trace(4, f"Unexpected response format:\n\t{response}\n\t{e}")
            response_text = ""
        images = []
        for url in extract_image_urls(response_text):
            image_data = self.download_image(url, timeout=timeout)
            if image_data:
                images.append(base64.b64encode(image_data).decode())
        if not images:
            debug.trace(4, f"Warning: no images in response: {response_text!r}")
        debug.trace(5, f"generate_image() => {[gh.elide(i) for i in images]}")
        return images


def main():
    """Entry point for testing"""
    debug.trace(4, "POE Client - OpenAI Compatible API")
    
    # Parse command line options, show usage if --help given
    LIST_MODELS_ARG = "list-models"
    COMMAND_ARG = "command"
    STDIO_ARG = "stdio"
    IMAGE_FILE_ARG = "image-file"
    IMAGE_QUALITY_ARG = "image-quality"
    REFERENCE_IMAGE_ARG = "reference-image"
    main_app = Main(
        description=__doc__.format(script=gh.basename(__file__)),
        boolean_options=[(LIST_MODELS_ARG, "List available LLM models"),
                         (STDIO_ARG, "Use stdin for command (and plain stdout for output)")],
        ## OLD: text_options=[(COMMAND_ARG, "Command or question for LLM")],
        text_options=[(COMMAND_ARG, "Command or question for LLM"),
                      ## OLD: (IMAGE_FILE_ARG, "Generate image for command and save in file")],
                      (IMAGE_FILE_ARG, "Generate image for command and save in file"),
                      ## OLD: (IMAGE_QUALITY_ARG, "Image quality (e.g., low, medium, high)")],
                      (IMAGE_QUALITY_ARG, "Image quality (e.g., low, medium, high)"),
                      (REFERENCE_IMAGE_ARG, "Starting image file for image-to-image generation")],
    )
    debug.assertion(main_app.parsed_args)
    list_models = main_app.get_parsed_option(LIST_MODELS_ARG)
    llm_command = main_app.get_parsed_option(COMMAND_ARG)
    use_stdio = main_app.get_parsed_option(STDIO_ARG)
    image_file = main_app.get_parsed_option(IMAGE_FILE_ARG)
    image_quality = main_app.get_parsed_option(IMAGE_QUALITY_ARG)
    reference_image = main_app.get_parsed_option(REFERENCE_IMAGE_ARG)
    if image_quality is not None and (not image_file or not image_quality.strip()):
        system.exit("Error: --image-quality requires --image-file and a non-empty quality.")
    if reference_image is not None and (not image_file or not reference_image.strip()):
        system.exit("Error: --reference-image requires --image-file and a non-empty filename.")
    if use_stdio:
        debug.assertion(not llm_command)
        llm_command = main_app.read_entire_input()
    image_b64 = None
    if reference_image is not None:
        if not llm_command:
            system.exit("Error: --reference-image requires an image prompt.")
        try:
            image_b64 = image_file_data_url(reference_image)
        except (OSError, ValueError) as error:
            system.exit(f"Error reading reference image {reference_image!r}: {error}")
    
    # Example usage
    ## OLD:
    ## if not POE_API:
    ##     system.exit("Error: POE_API environment variable not set. Cannot run client.")
    client = POEClient()
    if not client.api_key:
        system.exit(f"Error: API key for {client.provider} not set. Cannot run client.")
    try:
        ## OLD: client = POEClient()
        
        # Test model listing
        if list_models:
            models = client.list_models()
            ## OLD: print(f"Available models:\n\t{models}")
            ## TODO3: output to file (e.g., via file_utils.write_json)
            model_spec = json.dumps(models, indent=2)
            print(f"Available models:\n{model_spec}")
            
        # Test image generation
        if llm_command and image_file:
            ## OLD: images = client.generate_image(llm_command)
            ## OLD: images = client.generate_image(llm_command, quality=image_quality)
            images = client.generate_image(llm_command, quality=image_quality, image_b64=image_b64)
            if images:
                system.write_binary_file(image_file, base64.b64decode(images[0]))
            print(f"Image: {image_file if images else 'n/a'}")

        # Test basic ask functionality
        ## OLD: if llm_command:
        elif llm_command:
            response = client.ask(llm_command)
            print(f"Response:\n\t{response}" if not use_stdio else response)
        
    except:
        system.print_exception_info("Error testing client")

#-------------------------------------------------------------------------------

if __name__ == '__main__':
    debug.trace_current_context(6)
    debug.trace(5, f"module __doc__: {__doc__}")
    main()
