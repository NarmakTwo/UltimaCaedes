Shader "ULTRAKILL/BasicPortal" {
	Properties {
	}
    SubShader
    {
        Tags { "RenderType"="Opaque" }
        Cull Back
        ZClip Off
        ZWrite On
        ZTest LEqual

        // Pass 0: Composite portal surface
        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma target 3.0
            #include "UnityCG.cginc"

            sampler2D _PortalCompositeColor;
            sampler2D _PortalCompositeOutlineData;
            float4 _PortalClipPlane;
            float _InMirroredSpace;

            struct appdata
            {
                float4 vertex : POSITION;
                float2 uv : TEXCOORD0;
            };

            struct v2f
            {
                float4 pos : SV_POSITION;
                float4 screenPos : TEXCOORD0;
                float3 worldPos : TEXCOORD1;
            };

            struct fragOut
            {
                half4 color : SV_Target0;
                half4 outline : SV_Target1;
            };

            v2f vert(appdata v)
            {
                v2f o;
                o.pos = UnityObjectToClipPos(v.vertex);
                o.screenPos = ComputeScreenPos(o.pos);
                #if defined(SHADER_API_GLES3)
                    if (o.pos.w > 0.0 && o.pos.z < -o.pos.w) o.pos.z = -o.pos.w * 0.9999;
                #endif
                o.worldPos = mul(unity_ObjectToWorld, v.vertex).xyz;
                return o;
            }

            fragOut frag(v2f i)
            {
                if (dot(_PortalClipPlane.xyz, _PortalClipPlane.xyz) > 0.0001)
                {
                    clip(-(dot(i.worldPos, _PortalClipPlane.xyz) + _PortalClipPlane.w));
                }
                float2 uv = i.screenPos.xy / max(i.screenPos.w, 1e-5);
                if (_InMirroredSpace > 0.5)
                {
                    uv.x = 1.0 - uv.x;
                }
                fragOut o;
                o.color = tex2D(_PortalCompositeColor, uv);
                o.outline = tex2D(_PortalCompositeOutlineData, uv);
                return o;
            }
            ENDCG
        }

        // Pass 1: Infinite recursion fallback texture projection
        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma target 3.0
            #include "UnityCG.cginc"

            sampler2D _FallbackTex;
            float4x4 _FallbackViewMatrix;
            float4 _PortalClipPlane;

            struct appdata
            {
                float4 vertex : POSITION;
                float2 uv : TEXCOORD0;
            };

            struct v2f
            {
                float4 pos : SV_POSITION;
                float4 fallbackPos : TEXCOORD0;
                float3 worldPos : TEXCOORD1;
            };

            struct fragOut
            {
                half4 color : SV_Target0;
                half4 outline : SV_Target1;
            };

            v2f vert(appdata v)
            {
                v2f o;
                o.pos = UnityObjectToClipPos(v.vertex);
                float4 wp = mul(unity_ObjectToWorld, v.vertex);
                o.worldPos = wp.xyz;
                o.fallbackPos = ComputeScreenPos(mul(_FallbackViewMatrix, wp));
                #if defined(SHADER_API_GLES3)
                    if (o.pos.w > 0.0 && o.pos.z < -o.pos.w) o.pos.z = -o.pos.w * 0.9999;
                #endif
                return o;
            }

            fragOut frag(v2f i)
            {
                if (dot(_PortalClipPlane.xyz, _PortalClipPlane.xyz) > 0.0001)
                {
                    clip(-(dot(i.worldPos, _PortalClipPlane.xyz) + _PortalClipPlane.w));
                }
                float2 uv = i.fallbackPos.xy / max(i.fallbackPos.w, 1e-5);
                fragOut o;
                o.color = tex2D(_FallbackTex, saturate(uv));
                o.outline = half4(0.0, 0.0, 0.0, 0.0);
                return o;
            }
            ENDCG
        }
    }
}
